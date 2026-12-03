"""The Langfuse tracer: the client, the observation of each turn and the bounded exit (F16).

Red zone (Regras 10, 11, 14 and 15). What the tracer promises:

- everything that is sent passes through the mask of the logger (`masking`), and a failure of the
  mask drops the batch;
- the session in the trace is the hash of the ID, never the ID;
- no exception crosses the observation of the turn: it is closed with the error type and raised
  again after, so OpenTelemetry never records its message or its stack as an event;
- the exit waits at most `TRACE_FLUSH_TIMEOUT_SECONDS`.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING

from langfuse import Langfuse, propagate_attributes
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SpanExporter

from sustenido_sdr.logging import mask_sensitive
from sustenido_sdr.tracing import TRACE_FLUSH_TIMEOUT_SECONDS, TURN_TRACE_NAME, session_hash
from sustenido_sdr.tracing.handler import SanitizedCallbackHandler
from sustenido_sdr.tracing.masking import build_span_mask

if TYPE_CHECKING:
    from langchain_core.callbacks import BaseCallbackHandler
    from langfuse._client.span import LangfuseSpan

    from sustenido_sdr.agent import AgentReply
    from sustenido_sdr.config import Settings

logger = logging.getLogger("sustenido_sdr.tracing")

SHUTDOWN_FAILED_MESSAGE = "Tracer shutdown failed (%s)"


class _Turn:
    """The open observation of a turn."""

    def __init__(self, observation: LangfuseSpan) -> None:
        self._observation = observation

    def finish(self, reply: AgentReply) -> None:
        stats = reply.stats
        self._observation.update(
            input=reply.customer_text,
            output=reply.text,
            metadata={
                "intents": [intent.value for intent in reply.intents],
                "sources": [source.value for source in reply.sources],
                "status": reply.status.value,
                "guard": stats.guard.value,
                "model_calls": stats.model_calls,
                "duration_ms": stats.duration_ms,
            },
        )


class LangfuseTracer:
    """Traces the turns of the `chat` to Langfuse over the real SDK.

    `span_exporter`, `mask` and `flush_at` exist for the tests (F16 spec §3, decision 13): an
    in-memory exporter in place of the network one, a mask that fails, and a batch of one span.
    In production the defaults are used: the OTLP exporter of the SDK, the mask of the F01 logger.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        span_exporter: SpanExporter | None = None,
        mask: Callable[[str], str] = mask_sensitive,
        flush_at: int | None = None,
    ) -> None:
        if settings.langfuse_public_key is None or settings.langfuse_secret_key is None:
            raise ValueError("the tracer needs both Langfuse keys (Settings validates this)")
        public_key = settings.langfuse_public_key.get_secret_value()
        # Our own provider, not the global one, and without the `atexit` shutdown of the SDK's
        # default: the only wait at the exit is the bounded one of `shutdown` (F16 spec §3).
        self._client = Langfuse(
            public_key=public_key,
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            base_url=settings.langfuse_base_url,
            debug=False,
            tracer_provider=TracerProvider(shutdown_on_exit=False),
            span_exporter=span_exporter,
            mask_otel_spans=build_span_mask(mask),
            flush_at=flush_at,
        )
        self._handler = SanitizedCallbackHandler(public_key=public_key)

    @property
    def callbacks(self) -> tuple[BaseCallbackHandler, ...]:
        return (self._handler,)

    @contextmanager
    def turn(self, session_id: str) -> Iterator[_Turn]:
        # Caught here and raised again after the observation closed: an exception that crossed it
        # would be recorded, message and stack, in a field the mask does not reach.
        raised: BaseException | None = None
        with (
            self._client.start_as_current_observation(
                name=TURN_TRACE_NAME, as_type="span"
            ) as observation,
            propagate_attributes(session_id=session_hash(session_id)),
        ):
            try:
                yield _Turn(observation)
            except BaseException as error:  # noqa: BLE001 - raised again below
                raised = error
                observation.update(level="ERROR", status_message=type(error).__name__)
        if raised is not None:
            raise raised

    def shutdown(self, timeout: float = TRACE_FLUSH_TIMEOUT_SECONDS) -> None:
        """Send what is pending, waiting at most `timeout` seconds; what is left is lost."""
        done = threading.Event()

        def run() -> None:
            try:
                self._client.shutdown()
            except Exception as error:  # noqa: BLE001 - the exit must go on whatever happens
                logger.warning(SHUTDOWN_FAILED_MESSAGE, type(error).__name__)
            finally:
                done.set()

        # A daemon thread: a send that hangs must not keep the process alive past the wait.
        threading.Thread(target=run, name="tracer-shutdown", daemon=True).start()
        done.wait(timeout)
