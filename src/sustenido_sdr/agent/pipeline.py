"""The pipeline of one turn: the agent that answers each message as Morgana (F05 spec §3 and §5).

Red zone (Regras 1, 2, 8 to 10, 13, 15 and 16). Per message: validate the session, hold the turn
lock inside the 45 s of the message, load the window and the state, derive what Morgana asked for
last, route, call the handler of each intent, compose the reply (introduction, parts, closing
lines), pass the whole text through the guard step of F09 and record the turn. Nothing leaves
without the guard (`arquitetura.md`), not even the fixed texts and the instability message.

The handlers return facts and flags, never text; the text is either fixed (and checked by tests
against the validator) or drafted by the writer in one call from the fact block. Only the masked
message goes to the model and to the disk; the full phone lives in memory for the call of F07.
The pipeline is synchronous: the CLI calls it directly and the optional API adapts it at its edge.
"""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from sustenido_sdr.agent import texts
from sustenido_sdr.agent.calls import ModelCallPolicy, ModelUnavailableError, error_frames
from sustenido_sdr.agent.models import AgentReply, ReplyStatus, SessionStart, Source, TurnStats
from sustenido_sdr.agent.prompt import Topic, WriterBrief
from sustenido_sdr.agent.writer import MorganaWriter
from sustenido_sdr.catalog.models import CatalogAnswer, CatalogOutcome, CatalogRequest, ItemRole
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.clock import Clock
from sustenido_sdr.facts import Fact
from sustenido_sdr.guardrails import (
    HANDOFF_MESSAGE,
    UNKNOWN_PRODUCT_TEXT,
    Guardrails,
    GuardStatus,
    ScopeKind,
    ScopeResponse,
    Violation,
)
from sustenido_sdr.logging import mask_sensitive
from sustenido_sdr.orders import OrderLookup, OrderLookupResult, OrderOutcome
from sustenido_sdr.orders.levels import PAYMENT_LABEL
from sustenido_sdr.router import (
    Awaiting,
    HistoryMessage,
    Intent,
    IntentRouter,
    Role,
    RoutingResult,
)
from sustenido_sdr.router.extraction import mask_phones
from sustenido_sdr.router.service import DEFAULT_CLARIFICATION_QUESTION
from sustenido_sdr.session import (
    HistoryWriteError,
    InvalidMessageError,
    MessageRole,
    SessionError,
    SessionLocks,
    SessionState,
    SessionStore,
    StoredMessage,
)
from sustenido_sdr.store_info import StoreInfo, StoreInfoAnswer, StoreInfoTopic

# At most one closing question in this many replies (PRD §6 F05, flow of the manual §7.2).
CLOSING_QUESTION_INTERVAL = 3
# The facts of the requested product a discount refusal may show: the price and the PIX, with no
# percentage and no installment (F05 spec §3, Escopo no turno; F09 spec, Suposição 24).
DISCOUNT_FACT_LABELS = frozenset(
    {"produto", "preço", "preço original", "preço promocional", "preço no PIX"}
)

# A refusal or a request that answers the whole message: the handlers do not run for it.
_WHOLE_TURN_SCOPES = frozenset(
    {ScopeKind.PERSONAL_DATA_REQUEST, ScopeKind.DATA_DELETION, ScopeKind.DISCOUNT_REQUEST}
)
# The order of the parts in the reply, whatever the order of the intents (F05 spec §5).
_PART_ORDER = (
    Intent.PRODUCT,
    Intent.POLICY,
    Intent.ORDER,
    Intent.HUMAN,
    Intent.OUT_OF_SCOPE,
    Intent.CHAT,
)
_INSTALLMENT_PAYMENT = re.compile(r"cartão de crédito em (?P<count>[0-9]+) vezes")
# What the store can fail to read or write (F11): logged, and the reply goes on.
_STORAGE_ERRORS = (HistoryWriteError, InvalidMessageError, OSError)
_NO_VALUE = "-"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AgentComponents:
    """What the agent is made of; a test swaps any of them for a double."""

    router: IntentRouter
    writer: MorganaWriter
    catalog: CatalogService
    store_info: StoreInfo
    orders: OrderLookup
    guardrails: Guardrails
    sessions: SessionStore
    locks: SessionLocks
    clock: Clock
    calls: ModelCallPolicy


@dataclass(frozen=True)
class _Part:
    """A piece of the reply. `None` among the paragraphs marks where the drafted text goes."""

    paragraphs: tuple[str | None, ...]
    sources: tuple[Source, ...] = ()
    topic: Topic | None = None
    # The items of a listing that did not fit. When the drafted text leaves the number out, the
    # count text goes right after it (PRD §6 F06: "tenho mais 7 opções"; example 01).
    count_left: int | None = None

    @property
    def is_plain_draft(self) -> bool:
        return self.paragraphs == (None,)


def _fixed(text: str, *sources: Source) -> _Part:
    return _Part((text,), sources)


def _drafted(
    topic: Topic, *sources: Source, tail: str | None = None, count_left: int | None = None
) -> _Part:
    paragraphs = (None, tail) if tail is not None else (None,)
    return _Part(paragraphs, sources, topic, count_left)


@dataclass
class _Plan:
    """What the handlers left for the writing and the composition."""

    parts: list[_Part]
    facts: list[Fact] = field(default_factory=list)
    extras: list[str] = field(default_factory=list)
    awaiting: Awaiting | None = None
    deferred: bool = False
    # The parts that stand in for `parts` when the guard asks for a rewriting of a text that has no
    # drafted part (the clarification question, which falls back to the default one).
    rewrite_parts: list[_Part] | None = None


@dataclass
class _Turn:
    """The state of one message while it is answered."""

    session_id: str
    message: str
    deadline: float
    started: float
    window: list[StoredMessage]
    state: SessionState
    history: tuple[HistoryMessage, ...]
    awaiting: Awaiting | None
    model_calls: int = 0


@dataclass(frozen=True)
class _Outcome:
    text: str
    sources: tuple[Source, ...]
    introduced: bool
    awaiting: Awaiting | None
    guard: GuardStatus


class Agent:
    """Morgana in process: opens or resumes a session and answers each message."""

    def __init__(self, components: AgentComponents) -> None:
        self._c = components
        # What Morgana asked for in the last reply of each session and the state cannot tell: the
        # order number and the answer to a clarification. Lost with the process (F05 spec §3).
        self._awaiting: dict[str, Awaiting] = {}

    # -- sessions ---------------------------------------------------------------------------

    def open_session(self) -> SessionStart:
        """A new session with an ID issued by F11 and no messages."""
        return SessionStart(self._c.sessions.create_session(), ())

    def resume_session(self, session_id: str) -> SessionStart:
        """An existing session with the window of its last messages (up to 12).

        An ID that is malformed or that the server did not issue raises the F11 error, and no file
        is created (Regra 15).
        """
        self._c.sessions.require_session(session_id)
        return SessionStart(session_id, tuple(self._c.sessions.context(session_id)))

    # -- the turn ---------------------------------------------------------------------------

    def reply(self, session_id: str, message: str) -> AgentReply:
        """Answer one message (the flow of F05 spec §5).

        `ValueError` for an empty message; the session errors of F11 propagate (including
        `SessionBusyError` when the lock is not free inside the deadline); everything else becomes
        an `AgentReply`, with the instability message when the model does not answer in time.
        """
        if not message.strip():
            raise ValueError("message must not be empty")
        calls = self._c.calls
        # The deadline starts before the lock, so the wait for a busy session counts (PRD §6 F05).
        deadline = calls.new_deadline()
        started = time.perf_counter()
        self._c.sessions.require_session(session_id)
        with self._c.locks.hold(session_id, timeout=calls.remaining(deadline)):
            return self._turn(self._open_turn(session_id, message, deadline, started))

    def _open_turn(self, session_id: str, message: str, deadline: float, started: float) -> _Turn:
        window = self._c.sessions.context(session_id)
        state = self._c.sessions.load_state(session_id)
        history = tuple(
            HistoryMessage(role=Role(stored.role.value), text=stored.text) for stored in window
        )
        # The order number and the clarification live in memory; the phone is on disk, as the
        # order being looked up, so it survives a restart.
        awaiting = self._awaiting.get(session_id)
        if awaiting is None and state.pending_order_id is not None:
            awaiting = Awaiting.PHONE
        return _Turn(session_id, message, deadline, started, window, state, history, awaiting)

    def _turn(self, turn: _Turn) -> AgentReply:
        routing: RoutingResult | None = None
        outcome: _Outcome | None = None
        try:
            routing = self._route(turn)
            outcome = self._respond(turn, routing)
        except ModelUnavailableError:
            return self._unavailable(turn, routing)
        except SessionError:
            raise
        except Exception as error:  # noqa: BLE001 - the limit of a turn: log with the stack
            # The text of the error may carry the customer's words: its type and frames only.
            logger.error(
                "Unexpected error in the turn (%s)\n%s",
                type(error).__name__,
                mask_sensitive(error_frames(error)),
            )
        if outcome is None:
            outcome = self._handler_error(turn, routing)
        return self._finish(turn, routing, outcome)

    def _handler_error(self, turn: _Turn, routing: RoutingResult | None) -> _Outcome:
        """The fixed text of an unexpected error, through the guard like every reply (F05 spec §5).

        What failed may fail again in the composition (the store status, say): then the fixed
        text goes through the guard on its own, as the instability message does. An error of the
        guard itself propagates, so nothing leaves unchecked (`arquitetura.md`; Regra 2).
        """
        masked = _masked(turn, routing)
        try:
            return self._deliver(turn, masked, _Plan([_fixed(texts.HANDLER_ERROR_TEXT)]))
        except Exception as error:  # noqa: BLE001 - the limit of a turn: log with the stack
            logger.error(
                "Unexpected error composing the fixed text (%s)\n%s",
                type(error).__name__,
                mask_sensitive(error_frames(error)),
            )
        guarded = self._c.guardrails.guard(
            texts.HANDLER_ERROR_TEXT,
            regenerate=lambda violations: texts.HANDLER_ERROR_TEXT,
            customer_message=masked,
        )
        return _Outcome(guarded.text, (), False, None, guarded.status)

    def _route(self, turn: _Turn) -> RoutingResult:
        calls = self._c.calls
        routing = calls.run(
            lambda: self._c.router.route(turn.message, turn.history, turn.awaiting),
            deadline=turn.deadline,
        )
        turn.model_calls += routing.model_calls
        return routing

    # -- the handlers -----------------------------------------------------------------------

    def _respond(self, turn: _Turn, routing: RoutingResult) -> _Outcome:
        return self._deliver(turn, routing.masked_message, self._plan(turn, routing), routing)

    def _plan(self, turn: _Turn, routing: RoutingResult) -> _Plan:
        if routing.needs_clarification:
            question = routing.clarification_question or DEFAULT_CLARIFICATION_QUESTION
            return _Plan(
                [_fixed(question)],
                awaiting=Awaiting.CLARIFICATION,
                rewrite_parts=[_fixed(DEFAULT_CLARIFICATION_QUESTION)],
            )
        calls = self._c.calls
        masked = routing.masked_message
        entities = routing.entities
        intents = routing.intents
        plan = _Plan([], deferred=bool(routing.deferred_intents))

        catalog_answer: CatalogAnswer | None = None
        if Intent.PRODUCT in intents:
            request = CatalogRequest(
                message=masked,
                product=entities.product,
                category=entities.category,
                max_price=entities.max_price,
            )
            catalog_answer = calls.run(
                lambda: self._c.catalog.answer(request), deadline=turn.deadline
            )
            plan.facts.extend(catalog_answer.facts)

        discount_facts = _discount_facts(catalog_answer)
        scope = self._c.guardrails.scope_response(routing, facts=discount_facts)
        # The order number and the phone together are the legitimate flow of F07, which checks the
        # phone with the owner of the order: the refusal of F09 gives way to it (spec §3).
        if (
            scope is not None
            and scope.kind is ScopeKind.PERSONAL_DATA_REQUEST
            and entities.order_id is not None
            and entities.phone is not None
        ):
            scope = None
        if scope is not None and scope.kind in _WHOLE_TURN_SCOPES:
            plan.parts.append(_whole_turn_part(scope, bool(discount_facts)))
            return plan

        slot = _scope_slot(scope, intents)
        for intent in _PART_ORDER:
            if intent not in intents and intent is not slot:
                continue
            part = self._part(turn, routing, intent, plan, catalog_answer, scope, slot)
            if part is not None:
                plan.parts.append(part)
        if not plan.parts and turn.state.introduced:
            # Nothing to say from the handlers: talk, with no facts, as the chat intent does.
            plan.parts.append(_drafted(Topic(Intent.CHAT, (), {})))
        return plan

    def _part(
        self,
        turn: _Turn,
        routing: RoutingResult,
        intent: Intent,
        plan: _Plan,
        catalog_answer: CatalogAnswer | None,
        scope: ScopeResponse | None,
        slot: Intent | None,
    ) -> _Part | None:
        masked = routing.masked_message
        if intent is Intent.PRODUCT:
            if scope is not None and slot is Intent.PRODUCT:
                return _fixed(scope.text, Source.SCOPE)
            return _product_part(catalog_answer)
        if intent is Intent.POLICY:
            return self._policy_part(turn, routing, plan)
        if intent is Intent.ORDER:
            return self._order_part(turn, routing, plan)
        if intent is Intent.HUMAN:
            text = (
                f"{texts.EMPATHY_TEXT} {HANDOFF_MESSAGE}"
                if texts.is_complaint(masked)
                else HANDOFF_MESSAGE
            )
            return _fixed(text, Source.HANDOFF)
        if intent is Intent.OUT_OF_SCOPE:
            if scope is None or slot is not Intent.OUT_OF_SCOPE:
                return None
            if scope.kind is ScopeKind.OFF_TOPIC and texts.is_identity_question(masked):
                # The introduction already says it when this is the first reply.
                return _fixed(texts.IDENTITY_TEXT) if turn.state.introduced else None
            return _fixed(scope.text, Source.SCOPE)
        return self._chat_part(turn, masked, plan)

    def _policy_part(self, turn: _Turn, routing: RoutingResult, plan: _Plan) -> _Part:
        topic = (
            StoreInfoTopic(routing.entities.policy_topic.value)
            if routing.entities.policy_topic is not None
            else StoreInfoTopic.OTHER
        )
        answer: StoreInfoAnswer = self._c.calls.run(
            lambda: self._c.store_info.answer(routing.masked_message, topic),
            deadline=turn.deadline,
        )
        plan.facts.extend(answer.facts)
        if answer.no_information:
            return _fixed(texts.NO_INFORMATION_TEXT, Source.POLICY)
        signals = {"offer_active_promotions": answer.see_active_promotions}
        return _drafted(Topic(Intent.POLICY, answer.facts, signals), Source.POLICY)

    def _order_part(self, turn: _Turn, routing: RoutingResult, plan: _Plan) -> _Part:
        entities = routing.entities
        # The full digits exist only in this call, to be compared by F07 (Regra 10). F07 writes
        # state and counters, so it runs once, outside the retries of the call policy.
        phone = entities.phone.reveal_digits() if entities.phone is not None else None
        result = self._c.orders.lookup(turn.session_id, order_id=entities.order_id, phone=phone)
        plan.facts.extend(result.facts)
        if result.order_id is not None:
            plan.extras.append(f"pedido {result.order_id}")
        plan.extras.extend(_installment_extras(result.facts))
        if result.outcome in (OrderOutcome.ASK_ORDER_ID, OrderOutcome.NOT_FOUND):
            plan.awaiting = Awaiting.ORDER_ID
        return _order_outcome_part(result)

    def _chat_part(self, turn: _Turn, masked: str, plan: _Plan) -> _Part | None:
        introduce = not turn.state.introduced
        if texts.is_identity_question(masked):
            return None if introduce else _fixed(texts.IDENTITY_TEXT)
        if introduce and not plan.parts:
            return None  # the introduction, with its question, is the whole reply
        return _drafted(Topic(Intent.CHAT, (), {}))

    # -- composition and guard --------------------------------------------------------------

    def _deliver(
        self,
        turn: _Turn,
        masked: str,
        plan: _Plan,
        routing: RoutingResult | None = None,
    ) -> _Outcome:
        calls = self._c.calls
        introduce = not turn.state.introduced
        status = self._c.store_info.status()
        closed = None
        if not status.is_open:
            closed = texts.CLOSED_STORE_TEXT.format(next_opening=status.next_opening_text)
            plan.facts.extend(status.facts)
        may_close = _closing_allowed(turn.window)

        topics = tuple(part.topic for part in plan.parts if part.topic is not None)
        brief: WriterBrief | None = None
        draft: str | None = None
        if topics:
            best_guess = routing is not None and routing.proceeded_with_best_guess
            brief = WriterBrief(masked, topics, turn.history, best_guess)
            draft = calls.run(lambda: self._c.writer.draft(brief), deadline=turn.deadline)
            turn.model_calls += 1

        def compose(parts: Sequence[_Part], drafted: str | None) -> str:
            return _compose(parts, drafted, introduce, plan.deferred, closed, may_close)

        def rewrite(violations: tuple[Violation, ...]) -> str:
            if brief is None or draft is None:
                return compose(plan.rewrite_parts or plan.parts, None)
            rewritten = calls.run(
                lambda: self._c.writer.redraft(brief, draft, violations), deadline=turn.deadline
            )
            turn.model_calls += 1
            return compose(plan.parts, rewritten)

        guarded = self._c.guardrails.guard(
            compose(plan.parts, draft),
            regenerate=rewrite,
            facts=tuple(plan.facts),
            customer_message=masked,
            extra_values=tuple(plan.extras),
        )
        sources = list(dict.fromkeys(source for part in plan.parts for source in part.sources))
        if closed is not None and Source.POLICY not in sources:
            sources.append(Source.POLICY)
        introduced = introduce and guarded.text.startswith(texts.INTRODUCTION_TEXT)
        return _Outcome(guarded.text, tuple(sources), introduced, plan.awaiting, guarded.status)

    def _unavailable(self, turn: _Turn, routing: RoutingResult | None) -> AgentReply:
        """The model did not answer in time: the instability message, through the guard, with
        nothing recorded and what Morgana asked for left as it was."""
        masked = _masked(turn, routing)
        guarded = self._c.guardrails.guard(
            texts.INSTABILITY_MESSAGE,
            regenerate=lambda violations: texts.INSTABILITY_MESSAGE,
            customer_message=masked,
        )
        intents = routing.intents if routing is not None else ()
        stats = self._log_turn(turn, "unavailable", intents, (), guarded.status)
        return AgentReply(
            turn.session_id, guarded.text, intents, (), masked, ReplyStatus.UNAVAILABLE, stats
        )

    # -- recording --------------------------------------------------------------------------

    def _finish(self, turn: _Turn, routing: RoutingResult | None, outcome: _Outcome) -> AgentReply:
        masked = _masked(turn, routing)
        intents = routing.intents if routing is not None else ()
        self._record(turn, masked, intents, outcome)
        if outcome.awaiting is None:
            self._awaiting.pop(turn.session_id, None)
        else:
            self._awaiting[turn.session_id] = outcome.awaiting
        stats = self._log_turn(turn, "answered", intents, outcome.sources, outcome.guard)
        return AgentReply(
            turn.session_id,
            outcome.text,
            intents,
            outcome.sources,
            masked,
            ReplyStatus.ANSWERED,
            stats,
        )

    def _record(
        self, turn: _Turn, masked: str, intents: tuple[Intent, ...], outcome: _Outcome
    ) -> None:
        """Write the turn and, when the introduction went out, the flag. A failure is logged and
        the reply goes on: the customer must not lose the answer for a full disk."""
        sessions = self._c.sessions
        try:
            sessions.append_turn(
                turn.session_id,
                masked,
                outcome.text,
                intents=[intent.value for intent in intents],
                sources=[source.value for source in outcome.sources],
            )
        except _STORAGE_ERRORS as error:
            logger.error("Could not record the turn (%s)", type(error).__name__)
        if not outcome.introduced:
            return
        try:
            # Read again: F07 may have written the state during this turn.
            state = sessions.load_state(turn.session_id)
            sessions.save_state(
                turn.session_id,
                SessionState.model_validate(state.model_dump() | {"introduced": True}),
            )
        except _STORAGE_ERRORS as error:
            logger.error("Could not record the introduction (%s)", type(error).__name__)

    @staticmethod
    def _log_turn(
        turn: _Turn,
        status: str,
        intents: Sequence[Intent],
        sources: Sequence[Source],
        guard: GuardStatus,
    ) -> TurnStats:
        """Log the turn and return the numbers it logged: one measurement for both (F16)."""
        stats = TurnStats(
            guard=guard,
            model_calls=turn.model_calls,
            duration_ms=round((time.perf_counter() - turn.started) * 1000),
        )
        # Shapes only: never the customer's text nor the reply (Regras 10 and 14).
        logger.info(
            "Turn intents=%s sources=%s status=%s guard=%s model_calls=%d in %d ms",
            ",".join(intent.value for intent in intents) or _NO_VALUE,
            ",".join(source.value for source in sources) or _NO_VALUE,
            status,
            stats.guard.value,
            stats.model_calls,
            stats.duration_ms,
        )
        return stats


# -- pure helpers ---------------------------------------------------------------------------


def _masked(turn: _Turn, routing: RoutingResult | None) -> str:
    """The customer's message with the phone masked: the routing's, or the same mask when the
    routing did not happen (Regra 10)."""
    return routing.masked_message if routing is not None else mask_phones(turn.message)


def _discount_facts(answer: CatalogAnswer | None) -> tuple[Fact, ...]:
    if answer is None:
        return ()
    return tuple(
        fact
        for item in answer.items
        if item.role is ItemRole.REQUESTED
        for fact in item.facts
        if fact.label in DISCOUNT_FACT_LABELS
    )


def _scope_slot(scope: ScopeResponse | None, intents: tuple[Intent, ...]) -> Intent | None:
    """The part whose place the scope text takes (F05 spec §3, Escopo no turno)."""
    if scope is None:
        return None
    if scope.kind is ScopeKind.EMPTY_CATEGORY:
        return Intent.PRODUCT if Intent.PRODUCT in intents else Intent.OUT_OF_SCOPE
    if scope.kind is ScopeKind.ACCESSORY and Intent.OUT_OF_SCOPE not in intents:
        return Intent.PRODUCT if Intent.PRODUCT in intents else Intent.OUT_OF_SCOPE
    return Intent.OUT_OF_SCOPE


def _whole_turn_part(scope: ScopeResponse, with_data: bool) -> _Part:
    if scope.kind is ScopeKind.DATA_DELETION:
        return _fixed(scope.text, Source.SCOPE, Source.HANDOFF)
    if scope.kind is ScopeKind.DISCOUNT_REQUEST and with_data:
        return _fixed(scope.text, Source.DATA, Source.SCOPE)
    return _fixed(scope.text, Source.SCOPE)


def _product_part(answer: CatalogAnswer | None) -> _Part:
    if answer is None or answer.outcome is CatalogOutcome.NOT_FOUND:
        return _fixed(UNKNOWN_PRODUCT_TEXT, Source.DATA)
    signals: dict[str, object] = {
        "outcome": answer.outcome.value,
        "offer_handoff": answer.offer_handoff,
    }
    if answer.total is not None:
        signals["total"] = answer.total
        signals["remaining"] = answer.remaining
    left = answer.remaining if answer.outcome is CatalogOutcome.LISTING else None
    return _drafted(
        Topic(Intent.PRODUCT, answer.facts, signals), Source.DATA, count_left=left or None
    )


def _order_outcome_part(result: OrderLookupResult) -> _Part:
    sources = (Source.ORDER,)
    outcome = result.outcome
    if outcome is OrderOutcome.ASK_ORDER_ID:
        return _fixed(texts.ASK_ORDER_ID_TEXT, *sources)
    if outcome is OrderOutcome.NOT_FOUND:
        return _fixed(texts.ORDER_NOT_FOUND_TEXT.format(order_id=result.order_id), *sources)
    if outcome is OrderOutcome.WRONG_PHONE:
        left = texts.attempts_left_text(result.attempts_left or 0)
        return _fixed(f"{texts.WRONG_PHONE_TEXT} {left}", *sources)
    if outcome is OrderOutcome.BLOCKED:
        text = f"{texts.BLOCKED_TEXT} {HANDOFF_MESSAGE}"
        return _fixed(text, Source.ORDER, Source.HANDOFF)
    if outcome is OrderOutcome.DETAILS_UNAVAILABLE:
        return _fixed(texts.HANDLER_ERROR_TEXT, *sources)
    topic = Topic(Intent.ORDER, result.facts, {})
    if outcome is OrderOutcome.LEVEL_1:
        ask = (
            texts.VERIFICATION_EXPIRED_TEXT if result.verification_expired else texts.ASK_PHONE_TEXT
        )
        return _drafted(topic, *sources, tail=ask)
    return _drafted(topic, *sources)


def _installment_extras(facts: Sequence[Fact]) -> list[str]:
    """`Nx` for a payment "cartão de crédito em N vezes": the validator only reads that form."""
    extras = []
    for fact in facts:
        found = (
            _INSTALLMENT_PAYMENT.fullmatch(fact.canonical) if fact.label == PAYMENT_LABEL else None
        )
        if found is not None:
            extras.append(f"{int(found['count'])}x")
    return extras


def _closing_allowed(window: Sequence[StoredMessage]) -> bool:
    """Whether none of the last replies of Morgana in the window closed with the question."""
    replies = [message for message in window if message.role is MessageRole.ASSISTANT]
    recent = replies[-(CLOSING_QUESTION_INTERVAL - 1) :]
    return not any(texts.CLOSING_QUESTION in message.text for message in recent)


def _states_count(text: str, count: int) -> bool:
    """Whether the text has the number as a count of its own: not part of a price ("R$ 579,90"),
    an installment ("12x"), a percentage or another number."""
    return re.search(rf"(?<![\w.,]){count}(?![\w%]|[.,]\d)", text) is not None


def _compose(
    parts: Sequence[_Part],
    draft: str | None,
    introduce: bool,
    deferred: bool,
    closed: str | None,
    may_close: bool,
) -> str:
    """The reply: introduction, parts, offer to go on, closed-store line and closing question,
    in paragraphs separated by a blank line (F05 spec §5, Composição)."""
    body: list[str] = []
    draft_placed = False
    for part in parts:
        for paragraph in part.paragraphs:
            if paragraph is not None:
                body.append(paragraph)
            elif draft is not None and not draft_placed:
                # One drafted text for all the drafted parts, at the place of the first.
                body.append(draft)
                draft_placed = True
        if part.count_left and draft_placed and not _states_count(draft or "", part.count_left):
            body.append(texts.more_options_text(part.count_left))
    paragraphs: list[str] = []
    if introduce:
        introduction = texts.INTRODUCTION_TEXT
        if not body:
            introduction = f"{introduction} {texts.INTRODUCTION_QUESTION}"
        paragraphs.append(introduction)
    paragraphs.extend(body)
    plain_drafts = bool(parts) and all(part.is_plain_draft for part in parts)
    if deferred:
        paragraphs.append(texts.DEFERRED_INTENTS_TEXT)
    asks = bool(paragraphs) and paragraphs[-1].rstrip().endswith("?")
    if closed is not None:
        paragraphs.append(closed)
    if plain_drafts and may_close and not deferred and not asks:
        paragraphs.append(texts.CLOSING_QUESTION)
    return "\n\n".join(paragraphs)
