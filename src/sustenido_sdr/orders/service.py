"""Order lookup in two levels (F07 spec §5): one call per turn, made by F05 under the session's
turn lock.

Red zone (Regras 8 to 11). The order number alone gives level 1 (status and estimated delivery);
the owner's registered phone, or a session already verified as the owner, gives level 2. The
verification is written to disk before level 2 is released and keeps only the owner's
`customer_id`. Wrong phones are counted in the session and in the order, and the third one blocks
(Regra 9). Whatever cannot be read or written ends in `details_unavailable`, never in level 2. The
phone received exists only during the call: it is compared by F02 and never stored, logged or
returned (Regras 10 and 14). The log lines carry only the outcome, the order number and the error
type.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sustenido_sdr.orders.levels import level_1_facts, level_2_facts
from sustenido_sdr.orders.models import BlockScope, OrderLookupResult, OrderOutcome
from sustenido_sdr.session.errors import HistoryWriteError
from sustenido_sdr.session.models import SessionState

if TYPE_CHECKING:
    from sustenido_sdr.clock import Clock
    from sustenido_sdr.data.models import Order, OrderOwner
    from sustenido_sdr.data.store import DataStore
    from sustenido_sdr.facts import Fact
    from sustenido_sdr.session.attempts import OrderAttemptStore
    from sustenido_sdr.session.models import OrderAttempts
    from sustenido_sdr.session.store import SessionStore

logger = logging.getLogger(__name__)

# Wrong phones in a session, and for one order in any session, before the block (PRD §6 F07;
# Regra 9).
MAX_WRONG_PHONE_ATTEMPTS = 3
# How long an order stays blocked after its last wrong phone (PRD §6 F07; Regra 9).
ORDER_BLOCK_DURATION = timedelta(minutes=30)
# From the last confirmation of the phone (PRD §6 F07; Regra 9).
VERIFICATION_VALIDITY = timedelta(minutes=30)
# The order looked up in one turn, for a phone sent alone in the next (PRD §6 F07).
PENDING_ORDER_VALIDITY = timedelta(minutes=10)

# What F11 raises when it cannot write or quarantine a file, and the `OSError` it lets through
# when it cannot read one. Anything that depends on them fails closed (Regra 9).
_STORAGE_ERRORS = (HistoryWriteError, OSError)
_UNREADABLE_COUNTER = "unreadable counter"


def _within(start: datetime | None, validity: timedelta, now: datetime) -> bool:
    """Whether `now` is in `[start, start + validity)`, measured as elapsed time (UTC).

    A clock that went back (another REFERENCE_DATE) puts `now` before `start`, which is outside:
    a verification or a pending order from the "future" is not trusted (fail closed).
    """
    if start is None:
        return False
    elapsed = now.astimezone(UTC) - start.astimezone(UTC)
    return timedelta(0) <= elapsed < validity


def _session_blocked(state: SessionState) -> bool:
    """Blocked by the flag, or by a counter at the limit with no flag (an incoherent file)."""
    return state.verification_blocked or state.wrong_phone_attempts >= MAX_WRONG_PHONE_ATTEMPTS


def _order_blocked(counter: OrderAttempts, now: datetime) -> bool:
    """The order has 3 or more wrong phones and `now` is before 30 minutes after the last one.

    Elapsed time in UTC, so a clock that went back stays blocked. A counter without the date of
    its last attempt (F11 never writes one) counts as blocked.
    """
    if counter.wrong_attempts < MAX_WRONG_PHONE_ATTEMPTS:
        return False
    last = counter.last_wrong_at
    return last is None or now.astimezone(UTC) < last.astimezone(UTC) + ORDER_BLOCK_DURATION


def _changed(state: SessionState, **changes: object) -> SessionState:
    """A copy of the state with the changes, validated like a state read from disk."""
    return SessionState.model_validate(state.model_dump() | changes)


def _without_pending(state: SessionState) -> SessionState:
    return _changed(state, pending_order_id=None, pending_order_at=None)


def _without_expired(state: SessionState, now: datetime) -> tuple[SessionState, bool]:
    """The state without an expired verification or pending order, and whether the
    verification expired in this turn."""
    expired = False
    if state.verified_customer_id is not None and not _within(
        state.verified_at, VERIFICATION_VALIDITY, now
    ):
        state = _changed(state, verified_customer_id=None, verified_at=None)
        expired = True
    if state.pending_order_id is not None and not _within(
        state.pending_order_at, PENDING_ORDER_VALIDITY, now
    ):
        state = _without_pending(state)
    return state, expired


@dataclass(frozen=True)
class _Turn:
    """What the steps after the order is found share (spec §5, steps 5 to 11)."""

    session_id: str
    # The state as read from disk, and without what expired in this turn.
    loaded: SessionState
    state: SessionState
    now: datetime
    expired: bool
    order: Order
    facts: tuple[Fact, ...]

    @property
    def pending(self) -> SessionState:
        """The state with this order as the order being looked up (the two-turn flow)."""
        return _changed(self.state, pending_order_id=self.order.order_id, pending_order_at=self.now)


class OrderLookup:
    """The order lookup of one turn. Nothing is read or written at construction."""

    def __init__(
        self,
        data: DataStore,
        sessions: SessionStore,
        attempts: OrderAttemptStore,
        clock: Clock,
    ) -> None:
        self._data = data
        self._sessions = sessions
        self._attempts = attempts
        self._clock = clock

    def lookup(
        self, session_id: str, *, order_id: int | None = None, phone: str | None = None
    ) -> OrderLookupResult:
        """One turn: read the state once, decide, write what changed and return the result.

        `order_id` is the number F04 extracted, or `None`. `phone` is the text F05 takes from
        `PhoneNumber.reveal_digits()`, or `None`; it is only compared with the registered phone
        of the order's owner. Session errors (invalid or unknown ID) propagate: F05 validates the
        session at the start of the turn. Reads and writes that fail end in `details_unavailable`.
        """
        # Step 1: the state. An unreadable file already comes from F11 as the default state.
        try:
            loaded = self._sessions.load_state(session_id)
        except _STORAGE_ERRORS as error:
            return self._state_unavailable(order_id, type(error).__name__)
        now = self._clock.now()
        # Step 2: what expired leaves the state.
        state, expired = _without_expired(loaded, now)

        # Step 3: the order of the turn.
        turn_order_id = order_id if order_id is not None else state.pending_order_id
        if turn_order_id is None:
            # No order in the turn: a phone is neither compared, counted nor kept, and nothing is
            # looked up by phone, name or e-mail (Regra 11).
            blocked = phone is not None and _session_blocked(state)
            result = OrderLookupResult(
                OrderOutcome.BLOCKED if blocked else OrderOutcome.ASK_ORDER_ID,
                block=BlockScope.SESSION if blocked else None,
                verification_expired=expired,
            )
            return self._finish(session_id, loaded, state, result)

        # Step 4: an order that does not exist; nothing is compared or counted.
        order = self._data.get_order(turn_order_id)
        if order is None:
            result = OrderLookupResult(
                OrderOutcome.NOT_FOUND, turn_order_id, verification_expired=expired
            )
            return self._finish(session_id, loaded, _without_pending(state), result)

        turn = _Turn(session_id, loaded, state, now, expired, order, level_1_facts(order))

        # Step 5: a blocked session compares and counts no phone (Regra 9).
        if _session_blocked(state):
            return self._end(turn, OrderOutcome.BLOCKED, block=BlockScope.SESSION)

        # Step 6: the order's counter is read once per turn, before any comparison, and the
        # `unreadable` of this read holds for the whole turn (F11 spec §5; Regra 9).
        try:
            counter = self._attempts.get(order.order_id)
        except _STORAGE_ERRORS as error:
            return self._finish_unavailable(turn, type(error).__name__)
        if counter.unreadable:
            return self._finish_unavailable(turn, _UNREADABLE_COUNTER)

        # Step 7: a blocked order gives no level 2 to anyone, the verified owner included.
        if _order_blocked(counter, now):
            return self._end(turn, OrderOutcome.BLOCKED, block=BlockScope.ORDER)

        owner = self._data.order_owner(order.order_id)

        # Step 8: a session already verified as the owner; the phone is ignored and
        # `verified_at` stays, so looking up again does not extend the verification.
        if owner is not None and state.verified_customer_id == owner.customer_id:
            result = self._level_2(turn, owner)
            return self._finish(session_id, loaded, _without_pending(state), result)

        # Step 9: no phone, level 1.
        if phone is None:
            return self._end(turn, OrderOutcome.LEVEL_1)

        # Steps 10 and 11: the phone is compared with the owner's. An order without an owner has
        # nobody to match, so every phone is wrong.
        if owner is not None and self._data.phone_matches(owner.customer_id, phone):
            return self._verify(turn, owner)
        return self._wrong_phone(turn)

    def _verify(self, turn: _Turn, owner: OrderOwner) -> OrderLookupResult:
        """The phone matches: write the verification, and only then release level 2."""
        verified = _changed(
            turn.state,
            verified_customer_id=owner.customer_id,
            verified_at=turn.now,
            pending_order_id=None,
            pending_order_at=None,
        )
        try:
            # Never verified only in memory: if this fails, level 2 is not released (Regra 9).
            self._sessions.save_state(turn.session_id, verified)
        except _STORAGE_ERRORS as error:
            return self._unavailable(turn, type(error).__name__)
        return self._level_2(turn, owner)

    def _wrong_phone(self, turn: _Turn) -> OrderLookupResult:
        """Count the wrong phone in the order and in the session; the third one blocks."""
        session_attempts = turn.state.wrong_phone_attempts + 1
        changes: dict[str, object] = {"wrong_phone_attempts": session_attempts}
        session_limit = session_attempts >= MAX_WRONG_PHONE_ATTEMPTS
        if session_limit:
            # The block for the rest of the session also removes the verification (Regra 9).
            changes |= {
                "verification_blocked": True,
                "verified_customer_id": None,
                "verified_at": None,
            }
        counted = _changed(turn.pending, **changes)
        try:
            recorded = self._attempts.record_wrong(turn.order.order_id)
            self._sessions.save_state(turn.session_id, counted)
        except _STORAGE_ERRORS as error:
            return self._unavailable(turn, type(error).__name__)
        if recorded.unreadable:
            return self._unavailable(turn, _UNREADABLE_COUNTER)
        # When the session and the order reach the limit together, the session is reported: it
        # lasts longer.
        if session_limit:
            return self._result(turn, OrderOutcome.BLOCKED, block=BlockScope.SESSION)
        if recorded.wrong_attempts >= MAX_WRONG_PHONE_ATTEMPTS:
            return self._result(turn, OrderOutcome.BLOCKED, block=BlockScope.ORDER)
        left = min(
            MAX_WRONG_PHONE_ATTEMPTS - session_attempts,
            MAX_WRONG_PHONE_ATTEMPTS - recorded.wrong_attempts,
        )
        return self._result(turn, OrderOutcome.WRONG_PHONE, attempts_left=left)

    @staticmethod
    def _level_2(turn: _Turn, owner: OrderOwner) -> OrderLookupResult:
        facts = level_2_facts(turn.order, owner)
        return OrderLookupResult(
            OrderOutcome.LEVEL_2, turn.order.order_id, facts, verification_expired=turn.expired
        )

    @staticmethod
    def _result(
        turn: _Turn,
        outcome: OrderOutcome,
        *,
        attempts_left: int | None = None,
        block: BlockScope | None = None,
    ) -> OrderLookupResult:
        """A result with the level 1 facts of the order of the turn."""
        return OrderLookupResult(
            outcome,
            turn.order.order_id,
            turn.facts,
            attempts_left=attempts_left,
            block=block,
            verification_expired=turn.expired,
        )

    def _end(
        self, turn: _Turn, outcome: OrderOutcome, *, block: BlockScope | None = None
    ) -> OrderLookupResult:
        """End the turn with the level 1 facts; the order becomes the pending order."""
        result = self._result(turn, outcome, block=block)
        return self._finish(turn.session_id, turn.loaded, turn.pending, result)

    def _finish_unavailable(self, turn: _Turn, cause: str) -> OrderLookupResult:
        """`details_unavailable` that still leaves the order as the pending one."""
        result = self._unavailable(turn, cause)
        return self._finish(turn.session_id, turn.loaded, turn.pending, result)

    def _unavailable(self, turn: _Turn, cause: str) -> OrderLookupResult:
        """`details_unavailable` with only the level 1 facts: nothing is released, and nothing
        tells whether the phone matched (Regra 9). One WARNING with the cause."""
        logger.warning(
            "Order lookup ended in %s, order %s (%s)",
            OrderOutcome.DETAILS_UNAVAILABLE.value,
            turn.order.order_id,
            cause,
        )
        return self._result(turn, OrderOutcome.DETAILS_UNAVAILABLE)

    def _state_unavailable(self, order_id: int | None, cause: str) -> OrderLookupResult:
        """The state could not be read: nothing is decided and nothing is written. The level 1
        facts come only when the call brought the number of an existing order."""
        logger.warning(
            "Order lookup ended in %s, order %s (%s)",
            OrderOutcome.DETAILS_UNAVAILABLE.value,
            order_id,
            cause,
        )
        order = None if order_id is None else self._data.get_order(order_id)
        if order is None:
            return OrderLookupResult(OrderOutcome.DETAILS_UNAVAILABLE)
        return OrderLookupResult(
            OrderOutcome.DETAILS_UNAVAILABLE, order.order_id, level_1_facts(order)
        )

    def _finish(
        self,
        session_id: str,
        loaded: SessionState,
        state: SessionState,
        result: OrderLookupResult,
    ) -> OrderLookupResult:
        """Write the state once, at the end of the turn, only if it changed.

        These writes release nothing, so a failure is logged and the computed outcome stands.
        """
        if state != loaded:
            try:
                self._sessions.save_state(session_id, state)
            except _STORAGE_ERRORS as error:
                logger.warning(
                    "Order lookup ended in %s, order %s, and the session state was not saved (%s)",
                    result.outcome.value,
                    result.order_id,
                    type(error).__name__,
                )
        return result
