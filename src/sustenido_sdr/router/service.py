"""The routing flow of one customer message (PRD §6 F04; F04 spec §5).

Extract and mask by rule, ask the model for the intents, validate the answer by schema, retry once
for an invalid answer and fall back to `chat` after two. A failure of the provider becomes
`RouterUnavailableError`; the timeout and retry policy for transport failures is F05's.
"""

from __future__ import annotations

import logging
import time
import traceback
from collections.abc import Sequence

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage

from sustenido_sdr.config import Settings
from sustenido_sdr.logging import mask_sensitive
from sustenido_sdr.providers import build_chat_model
from sustenido_sdr.router.extraction import Extraction, extract
from sustenido_sdr.router.models import (
    CLARIFICATION_THRESHOLD,
    MAX_INTENTS,
    MAX_MODEL_CALLS,
    Awaiting,
    Entities,
    HistoryMessage,
    Intent,
    RouterModelOutput,
    RoutingResult,
)
from sustenido_sdr.router.prompt import build_request

ROUTER_TEMPERATURE = 0
MAX_MODEL_ATTEMPTS = MAX_MODEL_CALLS
DEFAULT_CLARIFICATION_QUESTION = (
    "Não entendi direitinho. Pode me contar com outras palavras o que você procura?"
)
UNAVAILABLE_MESSAGE = "The intent router could not reach the model."
SHORTCUT_CONFIDENCE = 1.0
FALLBACK_CONFIDENCE = 0.0

logger = logging.getLogger(__name__)


class RouterUnavailableError(Exception):
    """The model provider failed. The message is fixed: no cause, no context, no detail."""

    def __init__(self) -> None:
        super().__init__(UNAVAILABLE_MESSAGE)


class IntentRouter:
    """Classifies a customer message into at most 2 intents (F04 spec §5)."""

    def __init__(self, chat_model: BaseChatModel) -> None:
        self._chat_model = chat_model

    @property
    def chat_model(self) -> BaseChatModel:
        return self._chat_model

    def __repr__(self) -> str:
        # The model's own repr is not part of ours: nothing about its configuration is printed.
        return f"IntentRouter(chat_model={type(self._chat_model).__name__})"

    def route(
        self,
        message: str,
        history: Sequence[HistoryMessage] = (),
        awaiting: Awaiting | None = None,
    ) -> RoutingResult:
        """Route one message. `ValueError` for an empty message, `RouterUnavailableError` if the
        provider fails. The full phone never leaves this call: only `masked_message` does."""
        if not message.strip():
            raise ValueError("message must not be empty")
        started = time.perf_counter()
        extraction = extract(message, awaiting)
        if extraction.answers_awaiting:
            result = _shortcut(extraction)
        else:
            result = self._classify(extraction, history, awaiting)
        _log_routing(result, time.perf_counter() - started)
        return result

    def _classify(
        self,
        extraction: Extraction,
        history: Sequence[HistoryMessage],
        awaiting: Awaiting | None,
    ) -> RoutingResult:
        request = build_request(extraction.masked_message, history)
        output: RouterModelOutput | None = None
        calls = 0
        while output is None and calls < MAX_MODEL_ATTEMPTS:
            calls += 1
            output = self._ask_model(request)
        if output is None:
            logger.warning("Router output invalid twice; falling back to chat")
            return _fallback(extraction, calls)
        return _from_output(output, extraction, awaiting, calls)

    def _ask_model(self, request: list[BaseMessage]) -> RouterModelOutput | None:
        """One model call; `None` when the answer is invalid (the cause is logged by type only)."""
        failed = False
        try:
            response = self._chat_model.invoke(request)
        except Exception as error:  # noqa: BLE001 - provider boundary: fail closed, no detail
            failed = True
            # The SDK error can carry the request (phone, key): log its type and the code frames
            # only, never its text (Regra 14).
            logger.error(
                "Router model call failed (%s)\n%s",
                type(error).__name__,
                mask_sensitive("".join(traceback.format_tb(error.__traceback__))),
            )
        if failed:
            # Raised outside the `except`, so the provider error is neither cause nor context.
            raise RouterUnavailableError
        try:
            return RouterModelOutput.from_model_text(_text_of(response.content))
        except ValueError as error:
            logger.debug("Router output rejected (%s)", type(error).__name__)
            return None


def _text_of(content: str | list[str | dict[str, object]]) -> str:
    """The text of a model reply, which some models send as a list of content blocks."""
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif not isinstance(block, dict):
            # An odd shape from the provider is an invalid output (retry, then fallback), not a
            # crash outside the router.
            raise ValueError("unsupported content block")
        elif isinstance(block.get("text"), str):
            parts.append(str(block["text"]))
    return "".join(parts)


def _shortcut(extraction: Extraction) -> RoutingResult:
    """The customer sent only the value Morgana asked for: no model call (F04 spec §3)."""
    return RoutingResult(
        intents=(Intent.ORDER,),
        confidence=SHORTCUT_CONFIDENCE,
        entities=Entities(order_id=extraction.order_id, phone=extraction.phone),
        model_calls=0,
        masked_message=extraction.masked_message,
    )


def _fallback(extraction: Extraction, calls: int) -> RoutingResult:
    return RoutingResult(
        intents=(Intent.CHAT,),
        confidence=FALLBACK_CONFIDENCE,
        entities=Entities(order_id=extraction.order_id, phone=extraction.phone),
        needs_clarification=True,
        clarification_question=DEFAULT_CLARIFICATION_QUESTION,
        fallback=True,
        model_calls=calls,
        masked_message=extraction.masked_message,
    )


def _clean_intents(intents: Sequence[Intent]) -> tuple[tuple[Intent, ...], tuple[Intent, ...]]:
    """Without repeats and without `chat` next to another intent; returns (attended, deferred)."""
    distinct = list(dict.fromkeys(intents))
    if len(distinct) > 1:
        distinct = [intent for intent in distinct if intent is not Intent.CHAT]
    return tuple(distinct[:MAX_INTENTS]), tuple(distinct[MAX_INTENTS:])


def _with_the_order_intent(
    attended: tuple[Intent, ...], deferred: tuple[Intent, ...], order_id: int | None
) -> tuple[tuple[Intent, ...], tuple[Intent, ...]]:
    """An order number found by the rules brings `order` when there is room for it.

    PRD §6 F04 puts "devolução de um pedido" in `order`, but the model sent "recebi o pedido 7 e
    me arrependi, posso devolver?" to `policy` alone (example 03). The number alone releases only
    level 1, as it already does. An `out_of_scope` message keeps the model's call: a rule-change
    attempt that names an order gets no order data from it (Regra 13).
    """
    if order_id is None or Intent.ORDER in attended or Intent.OUT_OF_SCOPE in attended:
        return attended, deferred
    widened, _ = _clean_intents((*attended, Intent.ORDER))
    if Intent.ORDER not in widened:
        return attended, deferred
    return widened, tuple(intent for intent in deferred if intent is not Intent.ORDER)


def _from_output(
    output: RouterModelOutput,
    extraction: Extraction,
    awaiting: Awaiting | None,
    calls: int,
) -> RoutingResult:
    attended, deferred = _with_the_order_intent(
        *_clean_intents(output.intents), extraction.order_id
    )
    # Order number and phone come only from the rules (Regra 20), never from the model.
    entities = Entities(
        product=output.product,
        category=output.category,
        max_price=output.max_price_brl,
        order_id=extraction.order_id,
        phone=extraction.phone,
        policy_topic=output.policy_topic,
        accessory_type=output.accessory_type,
    )
    unsure = output.confidence < CLARIFICATION_THRESHOLD
    second_ambiguity = unsure and awaiting is Awaiting.CLARIFICATION
    asks = unsure and not second_ambiguity
    question = (output.clarification_question or DEFAULT_CLARIFICATION_QUESTION) if asks else None
    return RoutingResult(
        intents=attended,
        deferred_intents=deferred,
        confidence=output.confidence,
        entities=entities,
        needs_clarification=asks,
        clarification_question=question,
        proceeded_with_best_guess=second_ambiguity,
        model_calls=calls,
        masked_message=extraction.masked_message,
    )


def _log_routing(result: RoutingResult, seconds: float) -> None:
    # No customer text, no entity values: only the shape of the routing.
    logger.info(
        "Routed intents=%s deferred=%d confidence=%.2f model_calls=%d fallback=%s in %.0f ms",
        ",".join(intent.value for intent in result.intents),
        len(result.deferred_intents),
        result.confidence,
        result.model_calls,
        result.fallback,
        seconds * 1000,
    )


def build_router(settings: Settings, callbacks: Sequence[BaseCallbackHandler] = ()) -> IntentRouter:
    """The router over the configured chat model at temperature 0. No network call happens here.

    The callbacks (the Langfuse handler, F16) go to the chat model and see only its calls."""
    return IntentRouter(build_chat_model(settings, ROUTER_TEMPERATURE, callbacks))


__all__ = [
    "DEFAULT_CLARIFICATION_QUESTION",
    "IntentRouter",
    "RouterUnavailableError",
    "build_router",
]
