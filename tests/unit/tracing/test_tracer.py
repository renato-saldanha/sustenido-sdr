"""The Langfuse tracer: the shape of the trace, the session, the errors, the SDK log, the exit."""

from __future__ import annotations

import contextvars
import hashlib
import json
import logging
import threading
import time
from typing import Any

import httpx
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import format_span_id, format_trace_id

from sustenido_sdr.providers import FakeChatModel, build_chat_model
from sustenido_sdr.tracing import SESSION_HASH_LENGTH, TURN_TRACE_NAME, session_hash
from tests.conftest import (
    LANGFUSE_PUBLIC_SENTINEL,
    LANGFUSE_SECRET_SENTINEL,
    SENTINEL_KEY,
    leaks_secret,
)
from tests.unit.tracing.conftest import (
    ProviderError,
    SecretCarryingModel,
    StuckExporter,
    TracerKit,
    all_span_text,
    make_reply,
    spans_of,
    tracing_settings,
)

PHONE = "(67) 99789-0123"
OBSERVATION = "langfuse.observation"


def _generations(exporter: InMemorySpanExporter) -> list[Any]:
    return [
        span
        for span in spans_of(exporter)
        if span.attributes.get(f"{OBSERVATION}.type") == "generation"
    ]


def _turns(exporter: InMemorySpanExporter) -> list[Any]:
    return [span for span in spans_of(exporter) if span.name == TURN_TRACE_NAME]


def _decoded(value: object) -> object:
    """The SDK sends a string as it is and anything else as JSON."""
    try:
        return json.loads(str(value))
    except ValueError:
        return value


def test_session_hash_is_the_first_16_hex_digits_of_the_sha256() -> None:
    expected = hashlib.sha256(b"abc123XYZ-_").hexdigest()[:16]
    assert session_hash("abc123XYZ-_") == expected
    assert SESSION_HASH_LENGTH == 16 == len(session_hash("qualquer-id"))


def test_turn_has_input_output_metadata(tracer_kit: TracerKit) -> None:
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter)
    reply = make_reply(
        "O Takamine GD20 sai por R$ 2.199,00.",
        customer_text=f"quanto custa o GD20? meu tel é {PHONE}",
    )
    with tracer.turn(reply.session_id) as trace:
        trace.finish(reply)
    tracer.shutdown()

    (turn,) = _turns(exporter)
    attributes = dict(turn.attributes)
    assert attributes[f"{OBSERVATION}.type"] == "span"
    assert attributes[f"{OBSERVATION}.input"] == "quanto custa o GD20? meu tel é (67) *****-0123"
    assert attributes[f"{OBSERVATION}.output"] == "O Takamine GD20 sai por R$ 2.199,00."
    metadata = {
        key.removeprefix(f"{OBSERVATION}.metadata."): _decoded(value)
        for key, value in attributes.items()
        if key.startswith(f"{OBSERVATION}.metadata.")
    }
    assert metadata == {
        "intents": ["product"],
        "sources": ["data"],
        "status": "answered",
        "guard": "approved",
        "model_calls": 2,
        "duration_ms": 1834,
    }


def test_generations_nest_under_the_turn(tracer_kit: TracerKit) -> None:
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter)
    model = FakeChatModel(callbacks=list(tracer.callbacks), responses=["um", "dois"])
    reply = make_reply()
    with tracer.turn(reply.session_id) as trace:
        # The call policy of F05 runs each model call in another thread, with a copied context.
        for _ in range(2):
            thread = threading.Thread(
                target=contextvars.copy_context().run, args=(model.invoke, "oi")
            )
            thread.start()
            thread.join()
        trace.finish(reply)
    tracer.shutdown()

    (turn,) = _turns(exporter)
    generations = _generations(exporter)
    assert len(generations) == 2
    for generation in generations:
        assert generation.parent.span_id == turn.context.span_id
        assert format_trace_id(generation.context.trace_id) == format_trace_id(
            turn.context.trace_id
        )
    assert {format_span_id(g.context.span_id) for g in generations}.isdisjoint(
        {format_span_id(turn.context.span_id)}
    )


def test_session_is_the_hash_and_the_id_never_appears(tracer_kit: TracerKit) -> None:
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter)
    session_id = "abcde12345"
    model = FakeChatModel(callbacks=list(tracer.callbacks))
    reply = make_reply(session_id=session_id)
    with tracer.turn(session_id) as trace:
        model.invoke("oi")
        trace.finish(reply)
    tracer.shutdown()

    oracle = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
    spans = spans_of(exporter)
    assert len(spans) == 2
    assert all(span.attributes["session.id"] == oracle for span in spans)
    assert session_id not in all_span_text(exporter)


def test_exception_does_not_cross_the_turn(tracer_kit: TracerKit) -> None:
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter)

    class BoomError(RuntimeError):
        pass

    with pytest.raises(BoomError), tracer.turn("sessao-1234"):
        raise BoomError(f"detalhe {SENTINEL_KEY} {PHONE}")
    tracer.shutdown()

    (turn,) = _turns(exporter)
    attributes = dict(turn.attributes)
    assert attributes[f"{OBSERVATION}.level"] == "ERROR"
    assert attributes[f"{OBSERVATION}.status_message"] == "BoomError"
    assert turn.events == ()
    assert f"{OBSERVATION}.input" not in attributes
    assert f"{OBSERVATION}.output" not in attributes
    text = all_span_text(exporter)
    assert "99789" not in text
    assert not leaks_secret(SENTINEL_KEY, text)


def test_keyboard_interrupt_is_raised_again_after_the_turn_closes(tracer_kit: TracerKit) -> None:
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter)
    with pytest.raises(KeyboardInterrupt), tracer.turn("sessao-1234"):
        raise KeyboardInterrupt
    tracer.shutdown()
    assert dict(_turns(exporter)[0].attributes)[f"{OBSERVATION}.status_message"] == (
        "KeyboardInterrupt"
    )


def test_model_error_is_sanitized(tracer_kit: TracerKit) -> None:
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter)
    model = SecretCarryingModel(callbacks=list(tracer.callbacks))
    with tracer.turn("sessao-1234"), pytest.raises(ProviderError):
        model.invoke("oi")
    tracer.shutdown()

    (generation,) = _generations(exporter)
    assert generation.attributes[f"{OBSERVATION}.level"] == "ERROR"
    assert generation.attributes[f"{OBSERVATION}.status_message"] == "ProviderError"
    assert generation.status.description == "ProviderError"
    text = all_span_text(exporter)
    assert "99789" not in text
    for key in (SENTINEL_KEY, LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL):
        assert not leaks_secret(key, text)


@pytest.mark.filterwarnings("ignore:Model .* uses fixed sampling defaults:UserWarning")
def test_the_real_gemini_model_puts_no_key_in_the_spans(
    tracer_kit: TracerKit, network_attempts: list[tuple[object, ...]]
) -> None:
    """The doubles of the other tests hold no key, so their scan cannot fail. The real chat model,
    built by `build_chat_model` with the sentinel keys and the tracer's callbacks, holds the Gemini
    key; its call is refused at the socket, and no key reaches any field of the spans (Regra 14)."""
    settings = tracing_settings()
    exporter = InMemorySpanExporter()
    tracer = tracer_kit.build(exporter, settings=settings)
    model = build_chat_model(settings, 0.2, tracer.callbacks)
    model.max_retries = 0  # type: ignore[attr-defined]  # one refused attempt is enough
    with tracer.turn("sessao-1234"), pytest.raises(httpx.ConnectError):
        model.invoke(f"oi, meu telefone é {PHONE}")
    tracer.shutdown()

    assert network_attempts
    (generation,) = _generations(exporter)
    assert generation.attributes[f"{OBSERVATION}.status_message"] == "ConnectError"
    text = all_span_text(exporter)
    for key in (SENTINEL_KEY, LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL):
        assert not leaks_secret(key, text)
    assert "99789" not in text


class _Collector(logging.Handler):
    """What a handler of the application's root logger gets: the destination of the chat log."""

    def __init__(self) -> None:
        super().__init__(logging.NOTSET)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


def test_sdk_logs_become_a_fixed_warning(tracer_kit: TracerKit) -> None:
    tracer_kit.build(InMemorySpanExporter())
    # Not `caplog`: pytest hangs its own capture handler on the loggers that do not propagate, so
    # it would show the raw SDK records that the chat log never gets.
    collector = _Collector()
    root = logging.getLogger()
    root.addHandler(collector)
    try:
        sdk_logger = logging.getLogger("opentelemetry.exporter.otlp.proto.http.trace_exporter")
        try:
            raise ConnectionError(f"corpo-da-resposta-7781 {LANGFUSE_SECRET_SENTINEL}")
        except ConnectionError:
            sdk_logger.exception("Failed to export batch: %s", "corpo-da-resposta-7781")
        logging.getLogger("langfuse").warning("detalhe do SDK %s", "corpo-da-resposta-7781")
    finally:
        root.removeHandler(collector)
    assert collector.lines == [
        "Langfuse SDK problem in opentelemetry.exporter.otlp.proto.http.trace_exporter "
        "(ConnectionError)",
        "Langfuse SDK problem in langfuse (WARNING)",
    ]
    assert not logging.getLogger("langfuse").propagate
    assert not logging.getLogger("opentelemetry").propagate


@pytest.mark.timing
def test_shutdown_is_bounded(tracer_kit: TracerKit) -> None:
    exporter = StuckExporter()
    tracer = tracer_kit.build(exporter)
    reply = make_reply()
    with tracer.turn(reply.session_id) as trace:
        trace.finish(reply)
    started = time.monotonic()
    tracer.shutdown(timeout=1.0)
    elapsed = time.monotonic() - started
    assert exporter.entered.wait(5)
    assert 0.9 <= elapsed <= 2.5


def test_shutdown_never_raises(tracer_kit: TracerKit) -> None:
    tracer = tracer_kit.build(InMemorySpanExporter())
    tracer.shutdown()
    tracer.shutdown()
