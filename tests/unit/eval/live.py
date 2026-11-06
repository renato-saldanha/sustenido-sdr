"""Link of the live evaluation layers to the real Gemini API (F15 spec §3 and §5).

The golden and the adversarial modules use `live_evaluation` as their module fixture. It skips
with a notice when there is no `GOOGLE_API_KEY` (`SKIP_NO_KEY`) and inside a `pytest-xdist` worker
(`SKIP_XDIST`: the ceiling of calls and the spacing between them are per process, so four workers
would multiply both by four). Otherwise it copies `data/` to a temp dir, puts one meter on the
chat and embeddings calls (the one of the live test of F05, imported without moving it, Regra 20)
and hands over a `LiveEvaluation`, which builds one real agent per reference date, once per module:
the startup (manual and indexes) is paid per date, not per case, and each case still opens its own
new session (Regra 26).

The key is only passed to the settings: nothing here reads it for any other purpose or prints it
(Regras 14 and 28). Customer data is synthetic (Regra 29).
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from sustenido_sdr import startup
from sustenido_sdr.agent import Agent, start_agent
from sustenido_sdr.config import load_settings
from sustenido_sdr.data.store import get_data_store
from sustenido_sdr.startup import StartupError
from tests.conftest import DATA_DIR, REAL_GOOGLE_API_KEY
from tests.unit.agent.test_agent_live import (
    F01_CHECK_COUNT,
    Meter,
    _count_calls,
)

SKIP_NO_KEY = "GOOGLE_API_KEY is not set: live evaluation skipped"
SKIP_XDIST = (
    "the live evaluation runs in one process: use -n 0 so the call ceiling and the spacing hold"
)
# Spacing between model calls for a per-minute quota; `EVAL_LIVE_MIN_INTERVAL_SECONDS=0` turns it
# off. Test-only setting, like the ones of the router (F04) and of the agent (F05) measurements.
INTERVAL_VARIABLE = "EVAL_LIVE_MIN_INTERVAL_SECONDS"
DEFAULT_MIN_INTERVAL_SECONDS = 6.5
# Set by `pytest-xdist` in every worker process.
XDIST_WORKER_VARIABLE = "PYTEST_XDIST_WORKER"


class LiveEvaluation:
    """One real agent per reference date over a copy of `data/`, and the meter of the module."""

    def __init__(self, root: Path, meter: Meter, patch: pytest.MonkeyPatch) -> None:
        self.meter = meter
        self._root = root
        self._patch = patch
        # `start_agent` registers its checks once per process, and a second call would raise: each
        # assembly starts from the registry with the F01 checks only.
        self._base_registry = list(startup._REGISTRY[:F01_CHECK_COUNT])
        self._agents: dict[str, Agent] = {}
        self._failures: dict[str, str] = {}

    def agent_for(self, reference_date: str) -> Agent:
        """The agent of the reference date, built on first use; a failed startup is reported."""
        if reference_date not in self._agents and reference_date not in self._failures:
            try:
                self._agents[reference_date] = self._start(reference_date)
            except StartupError as exc:
                # The F01 check message (Portuguese, never the key) is what the cases show; it is
                # kept so the other cases of the date fail at once, without paying the startup.
                self._failures[reference_date] = f"agent startup failed for {reference_date}: {exc}"
        if reference_date in self._failures:
            # Raised outside the `except`, so the original error is not chained to the report.
            pytest.fail(self._failures[reference_date], pytrace=False)
        return self._agents[reference_date]

    def _start(self, reference_date: str) -> Agent:
        history_dir = self._root / "history" / reference_date.replace(":", "")
        history_dir.mkdir(parents=True)
        settings = load_settings(
            env_file=None,
            llm_mode="gemini",
            google_api_key=REAL_GOOGLE_API_KEY,
            data_dir=self._root / "data",
            history_dir=history_dir,
            reference_date=reference_date,
        )
        self._patch.setattr(startup, "_REGISTRY", list(self._base_registry))
        get_data_store.cache_clear()
        return start_agent(settings)


def live_evaluation(
    tmp_path_factory: pytest.TempPathFactory, ceiling: int
) -> Iterator[LiveEvaluation]:
    """The module fixture body: skip with a notice, or yield the evaluation with a call ceiling."""
    if not REAL_GOOGLE_API_KEY:
        pytest.skip(SKIP_NO_KEY)
    if os.environ.get(XDIST_WORKER_VARIABLE):
        pytest.skip(SKIP_XDIST)
    root = tmp_path_factory.mktemp("eval-live")
    shutil.copytree(DATA_DIR, root / "data")
    meter = Meter(ceiling, float(os.environ.get(INTERVAL_VARIABLE, DEFAULT_MIN_INTERVAL_SECONDS)))
    with pytest.MonkeyPatch.context() as patch:
        _count_calls(patch, meter)
        yield LiveEvaluation(root, meter, patch)
    get_data_store.cache_clear()


def announce_model_calls(config: pytest.Config, calls: int, ceiling: int) -> None:
    """Show `model calls in the module: N of <ceiling>` in the terminal, even for a passing test."""
    line = f"model calls in the module: {calls} of {ceiling}"
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter is None:
        print(line)
    else:
        reporter.write_line(line)
