"""The labeled set and the measuring support, without an LLM (F04 spec §7; Regra 26)."""

from __future__ import annotations

import csv
import re
from collections.abc import Sequence

import pytest

from sustenido_sdr.providers import FakeChatModel
from sustenido_sdr.router import (
    Awaiting,
    Entities,
    HistoryMessage,
    Intent,
    IntentRouter,
    RoutingResult,
)
from tests.conftest import DATA_DIR
from tests.unit import router_labeled_set
from tests.unit.router_labeled_set import (
    LABELED_SET_PATH,
    CallBudget,
    CallCeilingExceeded,
    LabeledCase,
    load_labeled_set,
    percentile,
    score,
)

MIN_LABELED_CASES = 40
MIN_CASES_PER_INTENT = 5
MIN_TYPO_CASES = 8
MIN_TWO_INTENT_CASES = 5
MESSAGES_PER_INTENT = 3


class ConstantRouter:
    """A stand-in router that always answers the same intents."""

    def __init__(self, *intents: Intent) -> None:
        self._intents = intents

    def route(
        self,
        message: str,
        history: Sequence[HistoryMessage] = (),
        awaiting: Awaiting | None = None,
    ) -> RoutingResult:
        return _result(*self._intents)


class OracleRouter:
    """A stand-in router that knows the expected intents of each message."""

    def __init__(self, cases: Sequence[LabeledCase]) -> None:
        self._expected = {case.message: case.expected for case in cases}

    def route(
        self,
        message: str,
        history: Sequence[HistoryMessage] = (),
        awaiting: Awaiting | None = None,
    ) -> RoutingResult:
        return _result(*sorted(self._expected[message], key=lambda intent: intent.value))


def _result(*intents: Intent) -> RoutingResult:
    return RoutingResult(
        intents=intents,
        confidence=0.9,
        entities=Entities(),
        model_calls=1,
        masked_message="x",
    )


def test_labeled_set_shape() -> None:
    data = load_labeled_set()
    assert set(data.per_intent) == set(Intent)
    everything = []
    for intent, messages in data.per_intent.items():
        assert len(messages) == MESSAGES_PER_INTENT
        assert len(set(messages)) == MESSAGES_PER_INTENT, intent
        everything.extend(messages)
    cases = data.labeled
    assert len(cases) >= MIN_LABELED_CASES
    everything.extend(case.message for case in cases)
    assert len(set(everything)) == len(everything), "a message appears twice"
    for intent in Intent:
        assert sum(intent in case.expected for case in cases) >= MIN_CASES_PER_INTENT, intent
    assert sum(case.typo for case in cases) >= MIN_TYPO_CASES
    assert sum(len(case.expected) == 2 for case in cases) >= MIN_TWO_INTENT_CASES
    assert all(1 <= len(case.expected) <= 2 for case in cases)
    assert any(case.history for case in cases)
    assert {case.awaiting for case in cases} <= {None, *Awaiting}


def test_labeled_set_has_no_personal_data() -> None:
    text = LABELED_SET_PATH.read_text(encoding="utf-8")
    lowered = text.casefold()
    only_digits = re.sub(r"\D", "", text)
    with (DATA_DIR / "desafio_tecnico_ai_eng - customers.csv").open(encoding="utf-8") as handle:
        customers = list(csv.DictReader(handle))
    assert customers
    for customer in customers:
        assert customer["name"].casefold() not in lowered
        assert customer["email"].casefold() not in lowered
        assert re.sub(r"\D", "", customer["phone"])[-8:] not in only_digits
    assert "@" not in text


def test_scorer_counts_exact_intent_sets() -> None:
    cases = [
        LabeledCase("a", frozenset({Intent.PRODUCT, Intent.POLICY})),
        LabeledCase("b", frozenset({Intent.PRODUCT})),
    ]
    report = score(ConstantRouter(Intent.POLICY, Intent.PRODUCT), cases)
    assert [item.correct for item in report.results] == [True, False]
    assert report.accuracy == 0.5
    assert report.accuracy_for(Intent.POLICY) == 1.0
    assert report.accuracy_for(Intent.PRODUCT) == 0.5
    assert report.accuracy_for(Intent.CHAT) == 0.0
    assert len(report.wrong()) == 1


def test_scorer_negative_control() -> None:
    cases = list(load_labeled_set().labeled)
    wrong_router = score(ConstantRouter(Intent.CHAT), cases)
    assert wrong_router.accuracy < 0.95
    assert not wrong_router.passes()
    right_router = score(OracleRouter(cases), cases)
    assert right_router.accuracy == 1.0
    assert right_router.passes()
    assert "accuracy 100.0%" in right_router.summary()


def test_empty_report_does_not_pass() -> None:
    assert not score(ConstantRouter(Intent.CHAT), []).passes()


def test_percentile_is_nearest_rank() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    assert percentile(values, 50) == 5.0
    assert percentile(values, 95) == 10.0
    assert percentile([3.0], 95) == 3.0


def test_call_ceiling_aborts_run() -> None:
    model = FakeChatModel(default_response='{"intents": ["chat"], "confidence": 0.9}')
    budget = CallBudget(ceiling=3)
    model.callbacks = [budget]
    router = IntentRouter(model)
    cases = [LabeledCase(f"mensagem {i}", frozenset({Intent.CHAT})) for i in range(5)]
    with pytest.raises(CallCeilingExceeded):
        score(router, cases, budget)
    assert len(model.requests) == 3
    assert budget.exceeded


def test_budget_paces_calls_without_real_sleeping(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = [100.0]
    slept: list[float] = []
    monkeypatch.setattr(router_labeled_set.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(router_labeled_set.time, "sleep", slept.append)
    budget = CallBudget(ceiling=10, min_interval=6.5)
    budget.wait_turn()  # nothing was called yet
    budget.on_chat_model_start({}, [])
    clock[0] += 2.0
    budget.wait_turn()
    clock[0] += 10.0
    budget.wait_turn()
    assert slept == [pytest.approx(4.5)]
    assert budget.calls == 1
