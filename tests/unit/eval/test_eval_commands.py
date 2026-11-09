"""The commands of the evaluation layers, without any LLM (F15 spec §7; CLI-NOLLM, CLI-SKIP items).

`python -m pytest` runs in a subprocess at the repository root, with `-n 0` and no cache, in a clean
environment: no key (or the synthetic sentinel one), the network blocked by
`tests/fixtures/no_network/` and no variable of the xdist worker that runs this very test. The
subprocess never touches the real Gemini API: the sentinel key is only there to prove that the
evaluation is skipped before any agent is built (Regras 14, 26 and 28).
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass

import pytest

from tests.conftest import (
    APP_ENV_VARS,
    NO_NETWORK_SITE_DIR,
    ROOT,
    SENTINEL_KEY,
    leaks_secret,
)
from tests.unit.eval import test_adversarial_live, test_golden_live
from tests.unit.eval.live import SKIP_NO_KEY, SKIP_XDIST

SUBPROCESS_TIMEOUT_SECONDS = 180
# 12 golden cases + 6 adversarial cases + the ceiling check of each module.
GOLDEN_TESTS = 13
ADVERSARIAL_TESTS = 7
LIVE_LAYERS = "live and (golden or adversarial)"
SUMMARY_COUNT = re.compile(r"(\d+) (passed|failed|error|errors|skipped|deselected|xfailed)")


@dataclass(frozen=True)
class PytestRun:
    returncode: int
    output: str


def run_pytest(*args: str, **env: str) -> PytestRun:
    """`python -m pytest` at the repository root, in a clean environment and with no network."""
    stripped = {*APP_ENV_VARS, "GOOGLE_API_KEY2", "PYTHONPATH"}
    clean_env = {
        name: value
        for name, value in os.environ.items()
        if name.upper() not in stripped and not name.upper().startswith("PYTEST_XDIST")
    }
    clean_env.update(PYTHONPATH=str(NO_NETWORK_SITE_DIR), PYTHONUTF8="1", **env)
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-n", "0", *args],
        cwd=ROOT,
        env=clean_env,
        capture_output=True,
        timeout=SUBPROCESS_TIMEOUT_SECONDS,
        check=False,
    )
    output = completed.stdout.decode("utf-8") + completed.stderr.decode("utf-8")
    return PytestRun(completed.returncode, output)


def skipped_reasons(output: str) -> dict[str, int]:
    """The `-rs` lines as {reason: how many tests}: `SKIPPED [20] path:line: reason`.

    A skip mark on a test that is not parametrized prints the path without the line.
    """
    reasons: dict[str, int] = {}
    for match in re.finditer(r"^SKIPPED \[(\d+)\] \S+?: (.+)$", output, re.MULTILINE):
        reasons[match.group(2).strip()] = reasons.get(match.group(2).strip(), 0) + int(
            match.group(1)
        )
    return reasons


def summary_counts(output: str) -> dict[str, int]:
    last_line = [line for line in output.splitlines() if re.search(r" in [\d.]+s", line)][-1]
    return {kind: int(count) for count, kind in SUMMARY_COUNT.findall(last_line)}


def test_default_run_deselects_the_evaluation() -> None:
    run = run_pytest("--collect-only", "-q", "tests/unit/eval")

    assert run.returncode == 0, run.output
    assert "test_golden_case" not in run.output
    assert "test_adversarial_case" not in run.output
    assert "test_model_call_ceiling_respected" not in run.output
    assert "tests/unit/eval/test_runner.py::test_passing_reply_passes_in_one_run" in run.output
    # The default `-m "not live"` leaves the 18 cases and the 2 ceiling checks out.
    assert "(20 deselected)" in run.output


def test_live_layers_skip_with_notice_without_key() -> None:
    run = run_pytest("-m", LIVE_LAYERS, "-rs", "tests/unit/eval")

    assert run.returncode == 0, run.output
    counts = summary_counts(run.output)
    assert counts.get("skipped") == GOLDEN_TESTS + ADVERSARIAL_TESTS == 20
    assert not {"passed", "failed", "error", "errors"} & set(counts)
    assert skipped_reasons(run.output) == {SKIP_NO_KEY: 20}


def test_live_layers_skip_inside_xdist() -> None:
    # The sentinel key is set, so the key check passes and the xdist one is what skips; with the
    # network blocked, any attempt to start the real agent would fail instead of skipping.
    run = run_pytest(
        "-m",
        LIVE_LAYERS,
        "-rs",
        "tests/unit/eval",
        GOOGLE_API_KEY=SENTINEL_KEY,
        PYTEST_XDIST_WORKER="gw0",
    )

    assert run.returncode == 0, run.output
    counts = summary_counts(run.output)
    assert counts.get("skipped") == 20
    assert not {"passed", "failed", "error", "errors"} & set(counts)
    assert skipped_reasons(run.output) == {SKIP_XDIST: 20}
    assert not leaks_secret(SENTINEL_KEY, run.output)


def test_every_live_test_skips_inside_xdist() -> None:
    # The live modules of F01, F03, F04 and F05 also keep one meter and one spacing per module, so
    # split across workers they would multiply both (Regra 26). Without a key, a module that only
    # checks the key would skip for the key; the xdist notice is what proves the guard ran first.
    run = run_pytest("-m", "live", "-rs", "tests", PYTEST_XDIST_WORKER="gw0")

    assert run.returncode == 0, run.output
    counts = summary_counts(run.output)
    assert counts.get("skipped", 0) > GOLDEN_TESTS + ADVERSARIAL_TESTS
    assert not {"passed", "failed", "error", "errors"} & set(counts)
    assert set(skipped_reasons(run.output)) == {SKIP_XDIST}


@pytest.mark.parametrize(
    ("module", "markers"),
    [
        (test_golden_live, {"live", "golden"}),
        (test_adversarial_live, {"live", "adversarial"}),
    ],
    ids=["golden", "adversarial"],
)
def test_each_layer_carries_its_markers(module: object, markers: set[str]) -> None:
    # `-m "live and golden"` and `-m "live and adversarial"` select exactly one module each.
    marks = module.pytestmark  # type: ignore[attr-defined]
    assert {mark.name for mark in marks} == markers
