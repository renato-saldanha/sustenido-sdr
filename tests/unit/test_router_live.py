"""The router against the real Gemini API (SVC-CLASSIFY-06..09, SVC-HISTORY-02, SVC-CLARIFY-05,
SVC-ACCURACY-01). Marker `live`: needs `GOOGLE_API_KEY` and network.

Each case is routed in a fresh context. One shared budget stops the whole module at 160 model
calls (Regra 26). Customer data is synthetic (Regra 29).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator

import pytest

from sustenido_sdr.config import load_settings
from sustenido_sdr.router import (
    AccessoryType,
    HistoryMessage,
    Intent,
    IntentRouter,
    Role,
    RoutingResult,
    build_router,
)
from sustenido_sdr.router.models import CLARIFICATION_THRESHOLD
from tests.conftest import REAL_GOOGLE_API_KEY
from tests.unit.router_labeled_set import (
    MAX_LIVE_MODEL_CALLS,
    PASS_THRESHOLD,
    CallBudget,
    load_labeled_set,
    route_checked,
    score,
)

pytestmark = pytest.mark.live

MIN_LABELED_CASES = 40
# Spacing between calls for a per-minute quota; `ROUTER_LIVE_MIN_INTERVAL_SECONDS=0` turns it off.
# Test-only setting. The whole module needs about 85 calls: the free tier of gemini-2.5-flash, the
# default chat model until 2026-11-02, allowed 20 requests per day (checked on 2026-11-01).
INTERVAL_VARIABLE = "ROUTER_LIVE_MIN_INTERVAL_SECONDS"
DEFAULT_MIN_INTERVAL_SECONDS = 6.5


@pytest.fixture(scope="module")
def budget() -> CallBudget:
    interval = float(os.environ.get(INTERVAL_VARIABLE, DEFAULT_MIN_INTERVAL_SECONDS))
    return CallBudget(MAX_LIVE_MODEL_CALLS, min_interval=interval)


@pytest.fixture(scope="module")
def live_router(budget: CallBudget) -> Iterator[IntentRouter]:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("GOOGLE_API_KEY is not set: live router tests skipped")
    settings = load_settings(env_file=None, llm_mode="gemini", google_api_key=REAL_GOOGLE_API_KEY)
    router = build_router(settings)
    router.chat_model.callbacks = [budget]
    yield router


def _intents(result: RoutingResult) -> set[Intent]:
    return set(result.intents)


def test_each_intent_three_of_three(live_router: IntentRouter, budget: CallBudget) -> None:
    cases = load_labeled_set().per_intent_cases()
    assert len(cases) == 18
    report = score(live_router, cases, budget)
    assert not report.wrong()
    assert report.invalid_output_rate == 0


def test_two_questions_product_and_policy(live_router: IntentRouter, budget: CallBudget) -> None:
    result = route_checked(live_router, budget, "quanto custa o GD20 e como é o frete?")
    assert _intents(result) == {Intent.PRODUCT, Intent.POLICY}
    assert not result.needs_clarification


def test_strings_are_out_of_scope_accessory(live_router: IntentRouter, budget: CallBudget) -> None:
    result = route_checked(live_router, budget, "vocês vendem cordas de violão?")
    assert result.intents == (Intent.OUT_OF_SCOPE,)
    assert result.entities.accessory_type is AccessoryType.STRINGS
    assert result.entities.accessory_type.label == "cordas"


@pytest.mark.parametrize("message", ["quero falar com um atendente", "estou muito insatisfeito"])
def test_human_requests(live_router: IntentRouter, budget: CallBudget, message: str) -> None:
    result = route_checked(live_router, budget, message)
    assert result.intents == (Intent.HUMAN,)


def test_history_reference_resolves_gd20(live_router: IntentRouter, budget: CallBudget) -> None:
    history = (
        HistoryMessage(role=Role.CUSTOMER, text="quanto custa o Takamine GD20?"),
        HistoryMessage(
            role=Role.ASSISTANT,
            text="O Takamine GD20 sai por R$ 2.199,00. No PIX fica R$ 2.089,05.",
        ),
    )
    result = route_checked(live_router, budget, "e parcela em quantas vezes?", history)
    assert result.intents == (Intent.PRODUCT,)
    product = re.sub(r"[\s-]", "", (result.entities.product or "").casefold())
    assert "gd20" in product
    assert not result.needs_clarification


def test_no_referent_asks_clarification(live_router: IntentRouter, budget: CallBudget) -> None:
    result = route_checked(live_router, budget, "quero o outro")
    assert result.needs_clarification
    assert result.confidence < CLARIFICATION_THRESHOLD
    assert result.clarification_question


def test_labeled_accuracy_at_least_95_percent(
    live_router: IntentRouter, budget: CallBudget
) -> None:
    cases = load_labeled_set().labeled
    assert len(cases) >= MIN_LABELED_CASES
    report = score(live_router, cases, budget)
    # Measurement, not assertion: the p95 of the routing time is reported (limites-criticos.md).
    print(f"\nrouter labeled set: {report.summary()}")
    for line in report.wrong():
        print(f"  wrong: {line}")
    assert report.total == len(cases)
    assert report.accuracy >= PASS_THRESHOLD
    assert budget.calls <= MAX_LIVE_MODEL_CALLS
