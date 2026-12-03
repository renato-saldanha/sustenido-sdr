"""LangSmith stays off in every run, with or without Langfuse (CLI-LANGSMITH-01 and -02).

The environment asks LangSmith to trace (`LANGSMITH_TRACING` and `LANGCHAIN_TRACING_V2`, with a
synthetic API key), the network is watched in the process, and a turn must not try a single
connection: with the tracing on, the Langfuse tracer is the only observer, and the prompts, which
go unmasked to LangSmith, never leave (F16 spec §3; Regras 10, 11 and 14).
"""

from __future__ import annotations

from langsmith.utils import tracing_is_enabled
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from tests.unit.chat_support import ChatRunner
from tests.unit.tracing.conftest import TracerKit, spans_of

QUESTION = "quanto custa o Takamine GD20?"


def test_langsmith_env_makes_no_connection_with_the_real_start(
    chat: ChatRunner,
    isolated_startup: None,
    langsmith_on_in_env: None,
    network_attempts: list[tuple[object, ...]],
) -> None:
    assert tracing_is_enabled() is True  # the environment does ask for it

    result = chat.run_real(lines=(QUESTION, "/sair"))

    assert result.code == 0, result.stderr
    assert "Morgana: " in result.stdout
    assert network_attempts == []
    assert tracing_is_enabled() is False


def test_langsmith_env_makes_no_connection_with_the_tracing_on(
    chat: ChatRunner,
    tracer_kit: TracerKit,
    langsmith_on_in_env: None,
    network_attempts: list[tuple[object, ...]],
) -> None:
    from tests.unit.tracing.test_chat_tracing import TRACING_ENV, script_product_turn

    script_product_turn(chat.harness)
    exporter = InMemorySpanExporter()
    assert tracing_is_enabled() is True

    result = chat.run(
        lines=(QUESTION, "/sair"),
        tracer_factory=tracer_kit.factory(exporter, flush_at=1),
        **TRACING_ENV,
    )

    assert result.code == 0
    assert network_attempts == []
    assert len(spans_of(exporter)) == 3
