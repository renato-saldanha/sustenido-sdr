"""`scripts/measure_router_latency.py`: where the router's time goes (README limitation 1).

No key and no network: the variants run over chat model doubles. What is checked is what the
measurement records, so that each number of its report means what it says. The refusal test is
the negative control of Regra 26: a variant that lost the provider's refusals would hide exactly
what variant B exists to show.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from google.genai.errors import ClientError
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_google_genai.chat_models import ChatGoogleGenerativeAIError

from sustenido_sdr.config import load_settings
from sustenido_sdr.router import HistoryMessage, Intent, IntentRouter, Role
from tests.unit import router_labeled_set
from tests.unit.router_labeled_set import CallBudget, CallCeilingExceeded, LabeledCase

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "measure_router_latency.py"
PRODUCT_REPLY = json.dumps(
    {
        "intents": ["product"],
        "confidence": 0.95,
        "product": "Tagima Memphis",
        "category": None,
        "max_price_brl": None,
        "policy_topic": None,
        "accessory_type": None,
        "clarification_question": None,
    }
)
PRODUCT_CASE = LabeledCase("qual o preço do violão Tagima Memphis?", frozenset({Intent.PRODUCT}))
SECRET_IN_ERROR = "(67) 99999-0123"
SENTINEL_KEY = "TEST-SENTINEL-KEY-0123456789abcdefXYZ"


def load_script() -> ModuleType:
    """The script by its path: `scripts/` is not a package."""
    spec = importlib.util.spec_from_file_location("measure_router_latency", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered before the run: `dataclass` looks its module up in `sys.modules`.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = load_script()


class ScriptedChatModel(BaseChatModel):
    """Hands out its outcomes in order: an exception is raised, a message is the reply."""

    outcomes: list[Any]
    calls: int = 0
    requests: list[list[BaseMessage]] = []

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        self.requests.append(list(messages))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return ChatResult(generations=[ChatGeneration(message=outcome)])


def refused(code: int) -> ChatGoogleGenerativeAIError:
    """The error the Gemini integration raises for a refused call: its own type, with the SDK's
    error, which holds the HTTP code, as the cause. The text carries a phone, as a request can."""
    try:
        raise ClientError(
            code,
            {"error": {"code": code, "status": "RESOURCE_EXHAUSTED", "message": SECRET_IN_ERROR}},
        )
    except ClientError as cause:
        error = ChatGoogleGenerativeAIError(f"Error calling model: {SECRET_IN_ERROR}")
        error.__cause__ = cause
        return error


def variant(name: str, model: ScriptedChatModel, *callbacks: Any) -> Any:
    model.callbacks = list(callbacks)
    return script.Variant(name, IntentRouter(model))


def test_a_refused_call_is_counted_with_its_http_code_and_never_its_text() -> None:
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=10)
    model = ScriptedChatModel(outcomes=[refused(429)])

    records = script.measure(
        [PRODUCT_CASE], [variant("B", model, budget, recorder)], recorder, budget
    )

    assert len(records) == 1
    record = records[0]
    assert record.ok is False
    assert record.error_code == 429
    assert record.error_type == "ChatGoogleGenerativeAIError"
    dumped = json.dumps([script.as_json(item) for item in records])
    assert SECRET_IN_ERROR not in dumped
    assert SECRET_IN_ERROR not in script.report([script.summarize("B", records)])


def test_the_tokens_and_the_reasoning_come_from_the_usage_of_the_reply() -> None:
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=10)
    reply = AIMessage(
        content=PRODUCT_REPLY,
        usage_metadata={
            "input_tokens": 2000,
            "output_tokens": 40,
            "total_tokens": 2340,
            "output_token_details": {"reasoning": 300},
        },
    )
    model = ScriptedChatModel(outcomes=[reply])

    records = script.measure(
        [PRODUCT_CASE], [variant("A", model, budget, recorder)], recorder, budget
    )

    record = records[0]
    assert record.ok is True
    assert record.correct is True
    assert record.model_calls == 1
    assert (record.input_tokens, record.output_tokens, record.reasoning_tokens) == (2000, 40, 300)


def test_the_run_stops_at_the_ceiling_before_the_call_reaches_the_model() -> None:
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=1)
    model = ScriptedChatModel(outcomes=[AIMessage(content=PRODUCT_REPLY)] * 2)
    records: list[Any] = []

    with pytest.raises(CallCeilingExceeded):
        script.measure(
            [PRODUCT_CASE, PRODUCT_CASE],
            [variant("A", model, budget, recorder)],
            recorder,
            budget,
            on_record=records.append,
        )

    assert model.calls == 1
    assert len(records) == 1


def test_a_run_that_stops_midway_keeps_on_disk_what_it_measured(tmp_path: Path) -> None:
    """The records go to the file as they are made: a run killed midway (out of memory, Ctrl+C)
    still leaves its first routings to read."""
    out = tmp_path / "run.jsonl"
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=1)
    model = ScriptedChatModel(outcomes=[AIMessage(content=PRODUCT_REPLY)] * 2)

    with script.RecordFile(out, {"model": "test-model"}) as sink:
        with pytest.raises(CallCeilingExceeded):
            script.measure(
                [PRODUCT_CASE, PRODUCT_CASE],
                [variant("A", model, budget, recorder)],
                recorder,
                budget,
                on_record=sink.write,
            )
        # Read while the file is still open, as after a kill: what was made is already there.
        lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
        records = script.load_records(out)

    assert lines[0] == {"run": {"model": "test-model"}}
    assert [line["variant"] for line in lines[1:]] == ["A"]
    assert records[0].correct is True


def test_the_floor_runs_every_few_messages_between_the_variants() -> None:
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=20)
    routed = ScriptedChatModel(outcomes=[AIMessage(content=PRODUCT_REPLY)] * 3)
    floor = ScriptedChatModel(outcomes=[AIMessage(content="ok")] * 2, callbacks=[budget, recorder])

    records = script.measure(
        [PRODUCT_CASE] * 3,
        [variant("A", routed, budget, recorder)],
        recorder,
        budget,
        floor=script.floor_probe(floor),
        floor_every=2,
    )

    assert [record.variant for record in records] == ["floor", "A", "A", "floor", "A"]
    assert floor.calls == 2


def test_the_summary_counts_latency_and_accuracy_over_the_calls_that_answered() -> None:
    def record(seconds: float, *, ok: bool = True, correct: bool = True, code: int | None = None):
        return script.CallRecord(
            variant="B",
            case=0,
            seconds=seconds,
            ok=ok,
            correct=correct if ok else None,
            model_calls=1,
            error_type=None if ok else "ChatGoogleGenerativeAIError",
            error_code=code,
            input_tokens=2000 if ok else 0,
            output_tokens=40 if ok else 0,
            reasoning_tokens=0,
        )

    records = [
        record(1.0),
        record(2.0),
        record(3.0, correct=False),
        record(10.0),
        record(50.0, ok=False, code=429),
    ]

    summary = script.summarize("B", records)

    # Nearest rank over the four answered calls: p50 is the 2nd (2.0 s), p95 the 4th (10.0 s).
    # The failure, slower than all of them, would make p95 and max 50.0 s if it were counted.
    assert (summary.p50, summary.p95, summary.max) == (2.0, 10.0, 10.0)
    assert summary.accuracy == 0.75
    assert summary.errors == {"429": 1}
    assert summary.answered == 4


def test_the_variants_change_only_what_they_isolate() -> None:
    """A is the chat model the application builds; B drops the SDK's own retries; C also turns
    the model's thinking off. Built only, never called: no network."""
    settings = load_settings(env_file=None, llm_mode="gemini", google_api_key=SENTINEL_KEY)

    models = script.build_variant_models(settings, ("A", "B", "C"), callbacks=())

    library_default = type(models["A"]).model_fields["max_retries"].default
    assert models["A"].max_retries == library_default
    assert models["A"].thinking_budget is None
    assert models["B"].max_retries == 0
    assert models["B"].thinking_budget is None
    assert models["C"].max_retries == 0
    assert models["C"].thinking_budget == 0
    assert {name: model.temperature for name, model in models.items()} == {"A": 0, "B": 0, "C": 0}


def test_each_message_is_routed_with_its_own_history_only() -> None:
    """Regra 26: a fresh context per sample. The second message carries a history; the first and
    the third do not, and nothing of one reaches the request of another."""
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=10)
    model = ScriptedChatModel(outcomes=[AIMessage(content=PRODUCT_REPLY)] * 3)
    earlier = HistoryMessage(role=Role.CUSTOMER, text="quanto custa o Yamaha C40?")
    with_history = LabeledCase("e esse em 10x?", frozenset({Intent.PRODUCT}), history=(earlier,))

    script.measure(
        [PRODUCT_CASE, with_history, PRODUCT_CASE],
        [variant("A", model, budget, recorder)],
        recorder,
        budget,
    )

    texts = [" ".join(str(message.content) for message in request) for request in model.requests]
    assert ["Yamaha C40" in text for text in texts] == [False, True, False]


class FrozenClock:
    """One clock for the call budget and the script's timing: `sleep` moves it forward instead
    of waiting, so a wait inside the timed routing would show in its seconds."""

    def __init__(self) -> None:
        self.now = 100.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def perf_counter(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


def test_the_calls_are_spaced_by_the_interval_outside_the_timed_routing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = FrozenClock()
    monkeypatch.setattr(router_labeled_set, "time", clock)
    monkeypatch.setattr(script, "time", clock)
    recorder = script.UsageRecorder()
    budget = CallBudget(ceiling=10, min_interval=6.5)
    model = ScriptedChatModel(outcomes=[AIMessage(content=PRODUCT_REPLY)] * 3)

    records = script.measure(
        [PRODUCT_CASE] * 3, [variant("A", model, budget, recorder)], recorder, budget
    )

    assert clock.sleeps == [6.5, 6.5]
    assert [record.seconds for record in records] == [0.0, 0.0, 0.0]


def test_a_plan_over_the_ceiling_stops_before_any_model_is_built(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("LLM_MODE", "gemini")
    monkeypatch.setenv("GOOGLE_API_KEY", SENTINEL_KEY)

    def no_model(*args: Any, **kwargs: Any) -> None:
        raise AssertionError("no chat model may be built past the ceiling")

    monkeypatch.setattr(script, "build_chat_model", no_model)

    code = script.main(["--max-calls", "10"])

    assert code == script.EXIT_FAILURE
    assert "181 calls planned, over the ceiling of 10." in capsys.readouterr().err
