"""`sustenido-sdr chat` with the tracing on, in the process: the `CLI-*` items of the F16 contract.

The chat runs as in F13 (the real agent over scripted chat doubles), with `LLM_MODE=gemini` and the
three sentinel keys, and with the test tracer: the real `LangfuseTracer` over an in-memory exporter,
which holds exactly what would be sent. Nothing here reaches the network or the Gemini.
"""

from __future__ import annotations

import json
import re
import time
import warnings
from collections.abc import Callable
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from sustenido_sdr.catalog.index import build_product_index
from sustenido_sdr.cli import chat as chat_module
from sustenido_sdr.policies import build_policy_index
from sustenido_sdr.router import IntentRouter
from tests.conftest import (
    LANGFUSE_PUBLIC_SENTINEL,
    LANGFUSE_SECRET_SENTINEL,
    SENTINEL_KEY,
    leaks_secret,
)
from tests.unit.agent.conftest import Harness, HarnessFactory
from tests.unit.agent.doubles import RaisingChatModel
from tests.unit.chat_support import ChatResult, ChatRunner, ScriptedStdin, session_lines
from tests.unit.tracing.conftest import (
    NETWORK,
    PHONE,
    RESPONSE_BODY_MARKER,
    FailingExporter,
    SecretCarryingModel,
    StuckExporter,
    TracerKit,
    all_span_text,
    spans_of,
)

OBSERVATION = "langfuse.observation"
QUESTION = "quanto custa o Takamine GD20?"
DRAFT = (
    "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00. No PIX fica R$ 2.089,05 (5% de "
    "desconto) e dá pra parcelar em até 12x de R$ 183,25 sem juros."
)
WRONG_DRAFT = DRAFT.replace("2.199,00", "2.099,00")
TRACING_ENV = {
    "LLM_MODE": "gemini",
    "GOOGLE_API_KEY": SENTINEL_KEY,
    "LANGFUSE_PUBLIC_KEY": LANGFUSE_PUBLIC_SENTINEL,
    "LANGFUSE_SECRET_KEY": LANGFUSE_SECRET_SENTINEL,
}
KEYS = (SENTINEL_KEY, LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL)
FAREWELL = "Até mais! 🎶"
TURN_LINE = re.compile(
    r"Turn intents=(?P<intents>\S+) sources=(?P<sources>\S+) status=(?P<status>\S+) "
    r"guard=(?P<guard>\S+) model_calls=(?P<calls>\d+) in (?P<ms>\d+) ms"
)
EXIT_LIMIT_SECONDS = 10
TURN_LIMIT_SECONDS = 2


def script_product_turn(harness: Harness, draft: str | tuple[str, ...] = DRAFT) -> None:
    harness.route(["product"], 0.9, product="Takamine GD20")
    harness.draft(*([draft] if isinstance(draft, str) else draft))


def turns(exporter: InMemorySpanExporter) -> list[ReadableSpan]:
    return sorted(
        (span for span in spans_of(exporter) if span.name == "chat-turn"),
        key=lambda span: span.start_time or 0,
    )


def generations(exporter: InMemorySpanExporter) -> list[ReadableSpan]:
    return [
        span
        for span in spans_of(exporter)
        if span.attributes.get(f"{OBSERVATION}.type") == "generation"
    ]


def metadata_of(span: ReadableSpan) -> dict[str, object]:
    prefix = f"{OBSERVATION}.metadata."
    return {
        key.removeprefix(prefix): json.loads(str(value))
        for key, value in span.attributes.items()
        if key.startswith(prefix)
    }


def log_turn_line(chat: ChatRunner) -> re.Match[str]:
    matches = [
        m
        for m in map(TURN_LINE.search, chat.log_file.read_text(encoding="utf-8").splitlines())
        if m
    ]
    assert matches, "no `Turn ...` line in the log file"
    return matches[-1]


def without_session_id(stdout: str) -> str:
    return re.sub(r"Sessão: \S+ \(use --session \S+ para retomar\)", "Sessão: <id>", stdout)


def traced(
    chat: ChatRunner,
    tracer_kit: TracerKit,
    *,
    exporter: object | None = None,
    lines: tuple[str, ...] = (QUESTION, "/sair"),
    mask: Callable[[str], str] | None = None,
    flush_at: int | None = 1,
    **kwargs: object,
) -> tuple[ChatResult, InMemorySpanExporter]:
    chosen = exporter if exporter is not None else InMemorySpanExporter()
    result = chat.run(
        lines=lines,
        tracer_factory=tracer_kit.factory(chosen, mask=mask, flush_at=flush_at),  # type: ignore[arg-type]
        **{**TRACING_ENV, **kwargs},  # type: ignore[arg-type]
    )
    return result, chosen  # type: ignore[return-value]


def untraced_stdout(
    make_harness: HarnessFactory,
    data_dir_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    script: Callable[[Harness], None],
    lines: tuple[str, ...],
) -> str:
    """The standard output of the same chat with the tracing off and the same scripted doubles."""
    harness = make_harness()
    script(harness)
    runner = ChatRunner(harness, data_dir_copy, monkeypatch, capsys)
    result = runner.run(lines=lines)
    assert result.code == 0
    return result.stdout


# -- the trace of a turn ------------------------------------------------------------------------


def test_trace_per_turn_with_generations(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness)

    result, exporter = traced(chat, tracer_kit)

    assert result.code == 0
    (turn,) = turns(exporter)
    both = generations(exporter)
    assert len(spans_of(exporter)) == 3
    assert len(both) == 2
    assert all(g.parent.span_id == turn.context.span_id for g in both)
    assert {g.context.trace_id for g in both} == {turn.context.trace_id}
    # The reply follows the erased typing indicator on the same line (a carriage return), not on a
    # new line.
    shown_text = result.stdout.split("Morgana: ", 1)[1]
    assert turn.attributes[f"{OBSERVATION}.input"] == QUESTION
    assert turn.attributes[f"{OBSERVATION}.output"] in shown_text
    assert turn.attributes[f"{OBSERVATION}.output"].startswith("Oi! Eu sou a Morgana")
    router_generation, writer_generation = sorted(both, key=lambda g: g.start_time or 0)
    assert QUESTION in str(router_generation.attributes[f"{OBSERVATION}.input"])
    assert "Takamine GD20" in str(router_generation.attributes[f"{OBSERVATION}.output"])
    assert "2.199,00" in str(writer_generation.attributes[f"{OBSERVATION}.output"])
    assert str(writer_generation.attributes[f"{OBSERVATION}.input"]).startswith("[")


def test_trace_with_regeneration(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness, (WRONG_DRAFT, DRAFT))

    result, exporter = traced(chat, tracer_kit)

    assert result.code == 0
    (turn,) = turns(exporter)
    both = generations(exporter)
    assert len(both) == 3
    assert all(g.parent.span_id == turn.context.span_id for g in both)
    metadata = metadata_of(turn)
    assert metadata["guard"] == "approved_after_regeneration"
    assert metadata["model_calls"] == 3


def test_metadata_matches_log_line(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness)

    result, exporter = traced(chat, tracer_kit)

    assert result.code == 0
    line = log_turn_line(chat)
    (turn,) = turns(exporter)
    metadata = metadata_of(turn)
    assert ",".join(metadata["intents"]) == line["intents"]  # type: ignore[arg-type]
    assert ",".join(metadata["sources"]) == line["sources"]  # type: ignore[arg-type]
    assert metadata["status"] == line["status"]
    assert metadata["guard"] == line["guard"]
    assert metadata["model_calls"] == int(line["calls"])
    assert metadata["duration_ms"] == int(line["ms"])


def test_turn_of_instability(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    failing = IntentRouter(RaisingChatModel())
    agent = chat.harness.with_components(router=failing)

    result, exporter = traced(chat, tracer_kit, agent=agent)

    assert result.code == 0
    assert "Estou com uma instabilidade aqui no momento." in result.stdout
    (turn,) = turns(exporter)
    metadata = metadata_of(turn)
    line = log_turn_line(chat)
    assert metadata["status"] == "unavailable" == line["status"]
    assert metadata["guard"] == line["guard"]
    assert metadata["model_calls"] == int(line["calls"])
    failed = generations(exporter)
    # The failed routing counts no model call in the turn; the retries are the three generations.
    assert len(failed) == 3
    assert all(g.attributes[f"{OBSERVATION}.level"] == "ERROR" for g in failed)


# -- the session --------------------------------------------------------------------------------


def test_session_hash_across_turns(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    import hashlib

    chat.harness.route(["chat"], 0.95)
    chat.harness.route(["chat"], 0.95)

    result, exporter = traced(chat, tracer_kit, lines=("oi", "tudo bem?", "/sair"))

    assert result.code == 0
    (shown,) = session_lines(result.stdout)
    oracle = hashlib.sha256(shown["id"].encode("utf-8")).hexdigest()[:16]
    first, second = turns(exporter)
    assert first.context.trace_id != second.context.trace_id
    assert first.attributes["session.id"] == second.attributes["session.id"] == oracle
    assert shown["id"] not in all_span_text(exporter)


def test_new_session_changes_hash(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    import hashlib

    chat.harness.route(["chat"], 0.95)
    chat.harness.route(["chat"], 0.95)

    result, exporter = traced(chat, tracer_kit, lines=("oi", "/novo", "oi de novo", "/sair"))

    assert result.code == 0
    first_session, second_session = session_lines(result.stdout)
    first, second = turns(exporter)
    for turn, session in ((first, first_session), (second, second_session)):
        assert (
            turn.attributes["session.id"]
            == (hashlib.sha256(session["id"].encode("utf-8")).hexdigest()[:16])
        )
    assert first.attributes["session.id"] != second.attributes["session.id"]
    assert first_session["id"] not in all_span_text(exporter)
    assert second_session["id"] not in all_span_text(exporter)


# -- the mask -----------------------------------------------------------------------------------


def test_phone_and_email_masked_in_what_is_sent(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    chat.harness.route(["chat"], 0.95)
    message = f"meu telefone é {PHONE} e meu e-mail é lucas.mendes@jmail.com"

    result, exporter = traced(chat, tracer_kit, lines=(message, "/sair"))

    assert result.code == 0
    (turn,) = turns(exporter)
    sent_input = str(turn.attributes[f"{OBSERVATION}.input"])
    assert "(67) *****-0123" in sent_input
    for generation in generations(exporter):
        encoded = str(generation.attributes[f"{OBSERVATION}.input"])
        assert json.loads(encoded)
        assert "l***@jmail.com" in encoded
    text = all_span_text(exporter)
    assert "(67) *****-0123" in text
    assert "l***@jmail.com" in text
    assert "99789" not in text
    assert "lucas.mendes" not in text


def test_mask_failure_drops_batch(
    chat: ChatRunner,
    tracer_kit: TracerKit,
    make_harness: HarnessFactory,
    data_dir_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script_product_turn(chat.harness)

    class BrokenMaskError(Exception):
        pass

    def broken(text: str) -> str:
        raise BrokenMaskError(text)

    result, exporter = traced(chat, tracer_kit, mask=broken)

    assert result.code == 0
    assert spans_of(exporter) == []
    log = chat.log_file.read_text(encoding="utf-8")
    assert "Trace masking failed (BrokenMaskError); batch dropped" in log
    baseline = untraced_stdout(
        make_harness,
        data_dir_copy,
        monkeypatch,
        capsys,
        script_product_turn,
        (QUESTION, "/sair"),
    )
    assert without_session_id(result.stdout) == without_session_id(baseline)


# -- the keys -----------------------------------------------------------------------------------


def test_sentinel_keys_never_leave(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness)

    result, exporter = traced(chat, tracer_kit, LOG_LEVEL="DEBUG")

    assert result.code == 0
    assert spans_of(exporter)
    log = chat.log_file.read_text(encoding="utf-8")
    for key in KEYS:
        assert not leaks_secret(key, all_span_text(exporter))
        assert not leaks_secret(key, result.stdout, result.stderr)
        assert not leaks_secret(key, log)


def test_model_error_text_never_leaves(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    agent = chat.harness.with_components(router=IntentRouter(SecretCarryingModel()))

    result, exporter = traced(chat, tracer_kit, agent=agent, LOG_LEVEL="DEBUG")

    assert result.code == 0
    failed = generations(exporter)
    assert failed
    for generation in failed:
        assert generation.attributes[f"{OBSERVATION}.status_message"] == "ProviderError"
        assert generation.status.description == "ProviderError"
    text = all_span_text(exporter)
    assert "99789" not in text
    log = chat.log_file.read_text(encoding="utf-8")
    for key in KEYS:
        assert not leaks_secret(key, text)
        assert not leaks_secret(key, result.stdout, result.stderr, log)


# -- isolation of the failures ------------------------------------------------------------------


def test_failing_export_keeps_reply(
    chat: ChatRunner,
    tracer_kit: TracerKit,
    make_harness: HarnessFactory,
    data_dir_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script_product_turn(chat.harness)

    result, _ = traced(chat, tracer_kit, exporter=FailingExporter())

    assert result.code == 0
    baseline = untraced_stdout(
        make_harness,
        data_dir_copy,
        monkeypatch,
        capsys,
        script_product_turn,
        (QUESTION, "/sair"),
    )
    assert without_session_id(result.stdout) == without_session_id(baseline)
    log = chat.log_file.read_text(encoding="utf-8")
    assert re.search(r"Langfuse SDK problem in \S+ \(\w+\)", log)
    assert RESPONSE_BODY_MARKER not in log
    assert not leaks_secret(LANGFUSE_SECRET_SENTINEL, log)


@pytest.mark.timing
def test_stuck_export_does_not_delay_turn(
    chat: ChatRunner,
    tracer_kit: TracerKit,
    make_harness: HarnessFactory,
    data_dir_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    def script(harness: Harness) -> None:
        for _ in range(2):
            harness.route(["chat"], 0.95)

    script(chat.harness)
    sent: dict[int, float] = {}
    answered: list[float] = []
    original_say = chat_module._say

    def timed_say(text: str = "") -> None:
        if text.startswith("Morgana: "):
            answered.append(time.monotonic())
        original_say(text)

    monkeypatch.setattr(chat_module, "_say", timed_say)
    stdin = ScriptedStdin(
        ["oi", "tudo bem?", "/sair"],
        before_read={i: (lambda i=i: sent.__setitem__(i, time.monotonic())) for i in range(2)},
    )
    exporter = StuckExporter()

    result = chat.run(
        stdin=stdin, tracer_factory=tracer_kit.factory(exporter, flush_at=1), **TRACING_ENV
    )

    assert result.code == 0
    assert exporter.entered.is_set()
    assert len(answered) == 2
    for index in range(2):
        assert answered[index] - sent[index] <= TURN_LIMIT_SECONDS
    monkeypatch.undo()
    baseline = untraced_stdout(
        make_harness, data_dir_copy, monkeypatch, capsys, script, ("oi", "tudo bem?", "/sair")
    )
    assert without_session_id(result.stdout) == without_session_id(baseline)


# -- the exit -----------------------------------------------------------------------------------


@pytest.mark.timing
def test_exit_without_network_within_ten_seconds(
    chat: ChatRunner,
    tracer_kit: TracerKit,
    network_attempts: list[tuple[object, ...]],
    make_harness: HarnessFactory,
    data_dir_copy: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    script_product_turn(chat.harness)
    left: list[float] = []
    stdin = ScriptedStdin(
        [QUESTION, "/sair"], before_read={1: lambda: left.append(time.monotonic())}
    )

    result = chat.run(stdin=stdin, tracer_factory=tracer_kit.factory(NETWORK), **TRACING_ENV)
    elapsed = time.monotonic() - left[0]

    assert result.code == 0
    assert elapsed <= EXIT_LIMIT_SECONDS
    assert "Traceback" not in result.stderr
    assert network_attempts, "the real exporter should have tried to reach Langfuse"
    baseline = untraced_stdout(
        make_harness,
        data_dir_copy,
        monkeypatch,
        capsys,
        script_product_turn,
        (QUESTION, "/sair"),
    )
    assert without_session_id(result.stdout) == without_session_id(baseline)


@pytest.mark.timing
def test_exit_with_stuck_export_within_ten_seconds(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness)
    left: list[float] = []
    stdin = ScriptedStdin(
        [QUESTION, "/sair"], before_read={1: lambda: left.append(time.monotonic())}
    )

    result = chat.run(
        stdin=stdin, tracer_factory=tracer_kit.factory(StuckExporter(), flush_at=1), **TRACING_ENV
    )
    elapsed = time.monotonic() - left[0]

    assert result.code == 0
    assert elapsed <= EXIT_LIMIT_SECONDS
    assert result.stdout.rstrip().endswith(FAREWELL)


def test_end_of_input_sends_pending(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness)

    # Without `/sair`: the input ends (Ctrl+D), and the batch is not full, so only the exit sends.
    result, exporter = traced(chat, tracer_kit, lines=(QUESTION,), flush_at=None)

    assert result.code == 0
    assert result.stdout.rstrip().endswith(FAREWELL)
    assert len(turns(exporter)) == 1
    assert len(generations(exporter)) == 2


def test_ctrl_c_at_the_prompt_sends_pending(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    script_product_turn(chat.harness)
    exporter = InMemorySpanExporter()
    stdin = ScriptedStdin([QUESTION], interrupt_at=1)

    result = chat.run(
        stdin=stdin, tracer_factory=tracer_kit.factory(exporter, flush_at=None), **TRACING_ENV
    )

    assert result.code == 0
    assert result.stdout.rstrip().endswith(FAREWELL)
    assert len(turns(exporter)) == 1
    assert len(generations(exporter)) == 2


# -- when the tracing is off, or cannot start ---------------------------------------------------


def test_the_tracer_is_not_built_without_tracing(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    built: list[object] = []

    def factory(settings: object) -> object:
        built.append(settings)
        raise AssertionError("the tracer must not be built")

    chat.harness.route(["chat"], 0.95)
    only_one_key = chat.run(lines=("oi", "/sair"), tracer_factory=factory)  # type: ignore[arg-type]
    fake_with_keys = chat.run(
        lines=("/sair",),
        tracer_factory=factory,  # type: ignore[arg-type]
        LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
    )

    assert only_one_key.code == 0
    assert fake_with_keys.code == 0
    assert built == []


def test_a_tracer_that_cannot_start_leaves_the_chat_untraced(
    chat: ChatRunner, tracer_kit: TracerKit
) -> None:
    class StartError(Exception):
        pass

    def failing(settings: object) -> object:
        raise StartError(f"detalhe {SENTINEL_KEY}")

    chat.harness.route(["chat"], 0.95)

    result = chat.run(lines=("oi", "/sair"), tracer_factory=failing, **TRACING_ENV)  # type: ignore[arg-type]

    assert result.code == 0
    assert "Morgana: " in result.stdout
    log = chat.log_file.read_text(encoding="utf-8")
    assert "Tracer not started (StartError); chat goes on without tracing" in log
    assert not leaks_secret(SENTINEL_KEY, log, result.stdout, result.stderr)


def test_a_tracer_that_fails_to_shut_down_still_leaves_a_clean_exit(
    chat: ChatRunner, tracer_kit: TracerKit
) -> None:
    """Review of PR #61: the tracer protocol says `shutdown` never raises, and the chat does not
    rely on it. A failure there is logged by type, the rest of the exit still runs (the warnings
    go back to Python) and the exit code is the usual one."""

    class ShutdownError(Exception):
        pass

    class FailingShutdownTracer:
        callbacks = ()

        def turn(self, session_id: str) -> object:
            raise AssertionError("no turn in this test")

        def shutdown(self, timeout: float = 5.0) -> None:
            raise ShutdownError(f"detalhe {SENTINEL_KEY}")

    showwarning_before = warnings.showwarning

    result = chat.run(
        lines=("/sair",),
        tracer_factory=lambda settings: FailingShutdownTracer(),  # type: ignore[arg-type,return-value]
        **TRACING_ENV,
    )

    assert result.code == 0
    assert FAREWELL in result.stdout
    assert result.stderr == ""
    log = chat.log_file.read_text(encoding="utf-8")
    assert "Tracer shutdown failed (ShutdownError); pending traces are lost" in log
    assert not leaks_secret(SENTINEL_KEY, log, result.stdout, result.stderr)
    assert warnings.showwarning is showwarning_before


# -- embeddings and indexes are not traced ------------------------------------------------------


def test_embeddings_and_indexes_not_traced(chat: ChatRunner, tracer_kit: TracerKit) -> None:
    harness = chat.harness
    harness.route(["product"], 0.9)
    harness.draft("Temos violões bons para quem está começando.")
    harness.route(["policy"], 0.9)
    harness.draft("Funcionamos de segunda a sábado.")
    built_after_callbacks: list[bool] = []
    started: list[int] = []
    exporter = InMemorySpanExporter()
    embeddings = DeterministicFakeEmbedding(size=64)

    def factory(settings: object, callbacks: object) -> object:
        # The real start builds both indexes after it received the callbacks.
        assert callbacks
        build_policy_index(harness.components.store_info._manual, embeddings, min_similarity=0.69)  # type: ignore[attr-defined]
        build_product_index(harness.store.products(), embeddings)
        built_after_callbacks.append(True)
        from tests.unit.chat_support import attach_callbacks

        return attach_callbacks(harness.agent, callbacks)  # type: ignore[arg-type]

    stdin = ScriptedStdin(
        ["tem violão bom pra iniciante?", "como funciona isso de vocês?", "/sair"],
        before_read={0: lambda: started.append(time.time_ns())},
    )

    result = chat.run(
        stdin=stdin,
        factory=factory,
        tracer_factory=tracer_kit.factory(exporter, flush_at=1),
        **TRACING_ENV,
    )

    assert result.code == 0
    assert built_after_callbacks == [True]
    spans = spans_of(exporter)
    assert spans
    assert all(
        span.name == "chat-turn" or span.attributes.get(f"{OBSERVATION}.type") == "generation"
        for span in spans
    )
    for turn in turns(exporter):
        children = [g for g in generations(exporter) if g.parent.span_id == turn.context.span_id]
        assert len(children) == metadata_of(turn)["model_calls"]
    assert min(span.start_time or 0 for span in spans) >= started[0]
