"""Support of the F16 tests: sentinel settings, the exporters and the test tracer.

The test tracer is the real `LangfuseTracer` over the SDK, with an in-memory span exporter in place
of the network one, so what the exporter holds is exactly what would be sent (F16 spec §3, decision
13): the mask hook has already run. Nothing here touches the network.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from sustenido_sdr.agent import AgentReply, ReplyStatus, Source, TurnStats
from sustenido_sdr.config import Settings, load_settings
from sustenido_sdr.guardrails import GuardStatus
from sustenido_sdr.router import Intent
from tests.conftest import LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL, SENTINEL_KEY

NETWORK = "network-exporter"
RESPONSE_BODY_MARKER = "corpo-da-resposta-7781"
# How long the stuck exporter blocks each export (F16 contract, Configuration).
STUCK_SECONDS = 60
SDK_LOGGER_NAMES = ("langfuse", "opentelemetry")


def tracing_settings(**overrides: object) -> Settings:
    """Settings with the tracing on: gemini mode and the three sentinel keys (no `.env`)."""
    values: dict[str, object] = {
        "llm_mode": "gemini",
        "google_api_key": SENTINEL_KEY,
        "langfuse_public_key": LANGFUSE_PUBLIC_SENTINEL,
        "langfuse_secret_key": LANGFUSE_SECRET_SENTINEL,
        **overrides,
    }
    return load_settings(env_file=None, **values)


def make_reply(
    text: str = "Resposta final.",
    *,
    customer_text: str = "quanto custa o Takamine GD20?",
    session_id: str = "sessao-1234",
    intents: tuple[Intent, ...] = (Intent.PRODUCT,),
    sources: tuple[Source, ...] = (Source.DATA,),
    status: ReplyStatus = ReplyStatus.ANSWERED,
    stats: TurnStats | None = None,
) -> AgentReply:
    return AgentReply(
        session_id=session_id,
        text=text,
        intents=intents,
        sources=sources,
        customer_text=customer_text,
        status=status,
        stats=stats or TurnStats(guard=GuardStatus.APPROVED, model_calls=2, duration_ms=1834),
    )


PHONE = "(67) 99789-0123"


class ProviderError(RuntimeError):
    """What an SDK would raise on a failed call; its text stands for a request body."""


class SecretCarryingModel(BaseChatModel):
    """Raises on every call an error whose text carries the three sentinel keys and a phone."""

    @property
    def _llm_type(self) -> str:
        return "secret-carrying"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        raise ProviderError(
            f"{SENTINEL_KEY} {LANGFUSE_PUBLIC_SENTINEL} {LANGFUSE_SECRET_SENTINEL} {PHONE}"
        )


class FailingExporter(SpanExporter):
    """Raises on every export, with a text that carries a response body and the secret key."""

    def __init__(self) -> None:
        self.attempts = 0

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.attempts += 1
        raise RuntimeError(f"{RESPONSE_BODY_MARKER} {LANGFUSE_SECRET_SENTINEL}")

    def shutdown(self) -> None:
        return None


class StuckExporter(SpanExporter):
    """Blocks every export for 60 s; `release` frees it so the test can end."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.entered = threading.Event()

    def export(self, spans: Sequence[ReadableSpan]) -> SpanExportResult:
        self.entered.set()
        self.release.wait(STUCK_SECONDS)
        return SpanExportResult.SUCCESS

    def shutdown(self) -> None:
        return None


@dataclass
class TracerKit:
    """Builds test tracers over the real SDK and cleans up what they leave behind."""

    created: list[object] = field(default_factory=list)
    exporters: list[SpanExporter] = field(default_factory=list)

    def build(
        self,
        exporter: SpanExporter | None | str = None,
        *,
        mask: Callable[[str], str] | None = None,
        flush_at: int | None = 1,
        settings: Settings | None = None,
    ):
        from sustenido_sdr.logging import mask_sensitive
        from sustenido_sdr.tracing.langfuse_tracer import LangfuseTracer
        from sustenido_sdr.tracing.logs import quiet_sdk_logs

        quiet_sdk_logs()
        # `NETWORK` asks for the SDK's own exporter, which the test blocks at the socket.
        if exporter is None:
            exporter = InMemorySpanExporter()
        tracer = LangfuseTracer(
            settings or tracing_settings(),
            span_exporter=None if exporter == NETWORK else exporter,  # type: ignore[arg-type]
            mask=mask or mask_sensitive,
            flush_at=flush_at,
        )
        self.created.append(tracer)
        self.exporters.append(exporter)  # type: ignore[arg-type]
        return tracer

    def factory(
        self,
        exporter: SpanExporter | None | str = None,
        *,
        mask: Callable[[str], str] | None = None,
        flush_at: int | None = 1,
    ) -> Callable[[Settings], object]:
        """The `tracer_factory` of `chat.run`: one tracer over the given exporter."""
        holder: list[object] = []

        def make(settings: Settings) -> object:
            tracer = self.build(exporter, mask=mask, flush_at=flush_at, settings=settings)
            holder.append(tracer)
            return tracer

        return make


def _reset_sdk_state() -> None:
    """The SDK keeps one resource manager per public key, for the life of the process."""
    from langfuse._client.resource_manager import LangfuseResourceManager

    LangfuseResourceManager._instances.clear()


def _stop_exporters(tracer: object) -> None:
    """End the retries of a send the network refused.

    The tracer's shutdown waits a bounded time, by design, and leaves the SDK's thread retrying in
    the background. In the test process that thread outlives the test, and the next test of the
    worker that watches the network saw its connections to Langfuse. Shutting the exporter down
    ends the retries at once.
    """
    provider = tracer._client._resources.tracer_provider  # type: ignore[attr-defined]
    for processor in provider._active_span_processor._span_processors:
        processor._batch_processor._exporter.shutdown()


@pytest.fixture
def tracer_kit() -> Iterator[TracerKit]:
    _reset_sdk_state()
    saved = {
        name: (
            logging.getLogger(name).level,
            logging.getLogger(name).propagate,
            list(logging.getLogger(name).handlers),
        )
        for name in SDK_LOGGER_NAMES
    }
    kit = TracerKit()
    yield kit
    for exporter in kit.exporters:
        if isinstance(exporter, StuckExporter):
            exporter.release.set()
    for tracer in kit.created:
        tracer.shutdown(timeout=2)  # type: ignore[attr-defined]
        _stop_exporters(tracer)
    _reset_sdk_state()
    for name, (level, propagate, handlers) in saved.items():
        logger = logging.getLogger(name)
        logger.setLevel(level)
        logger.propagate = propagate
        logger.handlers[:] = handlers


def spans_of(exporter: SpanExporter) -> list[ReadableSpan]:
    assert isinstance(exporter, InMemorySpanExporter)
    return list(exporter.get_finished_spans())


def span_texts(span: ReadableSpan) -> list[str]:
    """Every text of a span that the contract calls a field: name, attributes, status, events and
    resource."""
    texts = [span.name, str(span.status.description or "")]
    for value in dict(span.attributes or {}).values():
        texts.extend(str(item) for item in value) if isinstance(value, tuple) else texts.append(
            str(value)
        )
    for event in span.events:
        texts.append(event.name)
        texts.extend(str(value) for value in dict(event.attributes or {}).values())
    texts.extend(str(value) for value in dict(span.resource.attributes).values())
    return texts


def all_span_text(exporter: SpanExporter) -> str:
    return "\n".join(text for span in spans_of(exporter) for text in span_texts(span))
