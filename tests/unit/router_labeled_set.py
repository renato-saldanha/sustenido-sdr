"""Support for measuring the router on the labeled set (F04 spec §7; Regra 26).

Loads `tests/fixtures/router/labeled_messages.json`, routes each case with a fresh context (only
the case's own history and `awaiting`), scores exact intent sets, times each routing and counts
model calls against a fixed ceiling.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from langchain_core.callbacks import BaseCallbackHandler

from sustenido_sdr.router import (
    Awaiting,
    HistoryMessage,
    Intent,
    Role,
    RouterUnavailableError,
    RoutingResult,
)

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "router"
LABELED_SET_PATH = FIXTURES_DIR / "labeled_messages.json"
# Cost ceiling of one run of the live router tests (F04 spec §3, assumption 26; Regra 26).
MAX_LIVE_MODEL_CALLS = 160
PASS_THRESHOLD = 0.95
P50 = 50
P95 = 95


@dataclass(frozen=True)
class LabeledCase:
    message: str
    expected: frozenset[Intent]
    typo: bool = False
    history: tuple[HistoryMessage, ...] = ()
    awaiting: Awaiting | None = None


@dataclass(frozen=True)
class LabeledSet:
    per_intent: Mapping[Intent, tuple[str, ...]]
    labeled: tuple[LabeledCase, ...]

    def per_intent_cases(self) -> tuple[LabeledCase, ...]:
        return tuple(
            LabeledCase(message, frozenset({intent}))
            for intent, messages in self.per_intent.items()
            for message in messages
        )


class RouterLike(Protocol):
    def route(
        self,
        message: str,
        history: Sequence[HistoryMessage] = (),
        awaiting: Awaiting | None = None,
    ) -> RoutingResult: ...


class CallCeilingExceeded(Exception):
    """The run tried to pass the ceiling of model calls."""


class CallBudget(BaseCallbackHandler):
    """Counts the chat model calls and refuses the one that passes the ceiling.

    The router turns a provider error into `RouterUnavailableError`, so `raise_if_exceeded` is
    what stops the run at the next check; the call itself never reaches the model.
    """

    raise_error = True

    def __init__(self, ceiling: int = MAX_LIVE_MODEL_CALLS, min_interval: float = 0.0) -> None:
        self.ceiling = ceiling
        self.calls = 0
        # Pacing for provider quotas per minute; the wait is outside the timed routing.
        self.min_interval = min_interval
        self._last_call = float("-inf")

    def wait_turn(self) -> None:
        """Sleep until `min_interval` seconds have passed since the last model call started."""
        remaining = self._last_call + self.min_interval - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)

    @property
    def exceeded(self) -> bool:
        return self.calls > self.ceiling

    def raise_if_exceeded(self) -> None:
        if self.exceeded:
            raise CallCeilingExceeded(f"more than {self.ceiling} model calls in this run")

    def on_chat_model_start(self, serialized: dict[str, Any], messages: Any, **kwargs: Any) -> None:
        self.calls += 1
        self.raise_if_exceeded()
        self.wait_turn()  # only a retry of an invalid answer ever waits here
        self._last_call = time.monotonic()


def load_labeled_set(path: Path = LABELED_SET_PATH) -> LabeledSet:
    data = json.loads(path.read_text(encoding="utf-8"))
    per_intent = {Intent(name): tuple(messages) for name, messages in data["per_intent"].items()}
    labeled = tuple(
        LabeledCase(
            message=item["message"],
            expected=frozenset(Intent(name) for name in item["expected_intents"]),
            typo=bool(item["typo"]),
            history=tuple(
                HistoryMessage(role=Role(entry["role"]), text=entry["text"])
                for entry in item.get("history", [])
            ),
            awaiting=Awaiting(item["awaiting"]) if item.get("awaiting") else None,
        )
        for item in data["labeled"]
    )
    return LabeledSet(per_intent=per_intent, labeled=labeled)


def percentile(values: Sequence[float], rank: int) -> float:
    """Nearest-rank percentile (`rank` from 1 to 100) of a non-empty sequence."""
    ordered = sorted(values)
    index = max(0, math.ceil(rank / 100 * len(ordered)) - 1)
    return ordered[index]


@dataclass(frozen=True)
class CaseResult:
    case: LabeledCase
    got: frozenset[Intent]
    fallback: bool
    seconds: float

    @property
    def correct(self) -> bool:
        return self.got == self.case.expected


@dataclass(frozen=True)
class ScoreReport:
    results: tuple[CaseResult, ...] = field(default_factory=tuple)

    @property
    def total(self) -> int:
        return len(self.results)

    @property
    def accuracy(self) -> float:
        return sum(item.correct for item in self.results) / self.total if self.total else 0.0

    @property
    def invalid_output_rate(self) -> float:
        return sum(item.fallback for item in self.results) / self.total if self.total else 0.0

    def accuracy_for(self, intent: Intent) -> float:
        relevant = [item for item in self.results if intent in item.case.expected]
        return sum(item.correct for item in relevant) / len(relevant) if relevant else 0.0

    def latency(self, rank: int) -> float:
        return percentile([item.seconds for item in self.results], rank)

    def passes(self, threshold: float = PASS_THRESHOLD) -> bool:
        """The approval check: at least one case and an accuracy at or above the threshold."""
        return self.total > 0 and self.accuracy >= threshold

    def summary(self) -> str:
        per_intent = ", ".join(
            f"{intent.value}={self.accuracy_for(intent):.0%}" for intent in Intent
        )
        return (
            f"accuracy {self.accuracy:.1%} over {self.total} cases ({per_intent}); "
            f"invalid-output rate {self.invalid_output_rate:.1%}; "
            f"routing time p50 {self.latency(P50):.2f}s p95 {self.latency(P95):.2f}s"
        )

    def wrong(self) -> list[str]:
        return [
            f"{item.case.message!r}: expected {sorted(i.value for i in item.case.expected)}, "
            f"got {sorted(i.value for i in item.got)}"
            for item in self.results
            if not item.correct
        ]


def route_checked(
    router: RouterLike,
    budget: CallBudget | None,
    message: str,
    history: Sequence[HistoryMessage] = (),
    awaiting: Awaiting | None = None,
) -> RoutingResult:
    """One routing in a fresh context; stops the run if the call ceiling was passed."""
    if budget is not None:
        budget.wait_turn()
    return _route_unpaced(router, budget, message, history, awaiting)


def _route_unpaced(
    router: RouterLike,
    budget: CallBudget | None,
    message: str,
    history: Sequence[HistoryMessage],
    awaiting: Awaiting | None,
) -> RoutingResult:
    try:
        return router.route(message, history, awaiting)
    except RouterUnavailableError:
        if budget is not None:
            budget.raise_if_exceeded()
        raise


def route_case(
    router: RouterLike, case: LabeledCase, budget: CallBudget | None = None
) -> CaseResult:
    """Route one case in a fresh context and time it."""
    if budget is not None:
        budget.wait_turn()
    started = time.perf_counter()
    result = _route_unpaced(router, budget, case.message, case.history, case.awaiting)
    seconds = time.perf_counter() - started
    return CaseResult(case, frozenset(result.intents), result.fallback, seconds)


def score(
    router: RouterLike, cases: Sequence[LabeledCase], budget: CallBudget | None = None
) -> ScoreReport:
    return ScoreReport(tuple(route_case(router, case, budget) for case in cases))
