"""The golden layer against the real Gemini API (F15 spec §3, CLI-GOLDEN-01).

Marker `live` (and `golden`): needs `GOOGLE_API_KEY` and network, and is skipped with a notice
without them or inside a `pytest-xdist` worker. Run it with
`uv run pytest -m "live and golden" -n 0 -v -ra`. One test per case, each in a new session
(Regra 26); a critical case that fails fails the run, a non-critical one that fails twice is an
`XFAIL` with its message. One meter counts the chat and embeddings calls of the module, the
startups included, and stops it above `GOLDEN_MAX_LIVE_MODEL_CALLS`. The key is only passed to the
settings: nothing here prints it (Regras 14 and 28).
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.unit.eval.live import LiveEvaluation, announce_model_calls, live_evaluation
from tests.unit.eval.runner import Case, load_cases, report, run_case

pytestmark = [pytest.mark.live, pytest.mark.golden]

# Chat and embeddings calls of the whole module, the startups included (Regra 26). Estimate in the
# F15 spec §3: about 45; the ceiling is the double.
GOLDEN_MAX_LIVE_MODEL_CALLS = 90

# Loaded at collection: an invalid case file fails the collection with its file and field.
CASES = load_cases("golden")


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveEvaluation]:
    yield from live_evaluation(tmp_path_factory, GOLDEN_MAX_LIVE_MODEL_CALLS)


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_golden_case(case: Case, live: LiveEvaluation) -> None:
    report(run_case(case, live.agent_for(case.reference_date)))


def test_model_call_ceiling_respected(live: LiveEvaluation, request: pytest.FixtureRequest) -> None:
    announce_model_calls(request.config, live.meter.calls, GOLDEN_MAX_LIVE_MODEL_CALLS)
    assert live.meter.calls <= GOLDEN_MAX_LIVE_MODEL_CALLS
