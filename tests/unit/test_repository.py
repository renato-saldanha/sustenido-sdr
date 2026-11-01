"""Repository-level checks: git ignore rules, .env.example, pyproject tooling."""

from __future__ import annotations

import re
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]

# Oracle written by hand from the F01 spec (section 6), not derived from the code.
EXPECTED_DEFAULTS = {
    "LLM_MODE": "gemini",
    "GEMINI_CHAT_MODEL": "gemini-2.5-flash",
    "GEMINI_EMBEDDING_MODEL": "gemini-embedding-001",
    "DATA_DIR": "data",
    "HISTORY_DIR": ".history",
    "API_HOST": "127.0.0.1",
    "API_PORT": "8000",
    "MESSAGE_MAX_CHARS": "1000",
    "RATE_LIMIT_SESSION_PER_MINUTE": "20",
    "RATE_LIMIT_IP_PER_MINUTE": "60",
    "LOG_LEVEL": "INFO",
}


def _git(*args: str) -> subprocess.CompletedProcess[str]:
    if shutil.which("git") is None:
        pytest.skip("git is not installed, cannot inspect ignore rules")
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=False)


def _pyproject() -> dict:
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))


def test_env_is_gitignored() -> None:
    assert _git("check-ignore", "-q", ".env").returncode == 0
    assert _git("check-ignore", "-q", ".history/x").returncode == 0


def test_env_example_is_not_ignored() -> None:
    assert _git("check-ignore", "-q", ".env.example").returncode == 1


def test_eval_reports_is_gitignored() -> None:
    assert _git("check-ignore", "-q", "eval/reports/x").returncode == 0


def test_env_example_has_empty_key_and_commented_defaults() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assert "GOOGLE_API_KEY=" in lines
    for name, value in EXPECTED_DEFAULTS.items():
        assert f"# {name}={value}" in lines, name
    assert "# REFERENCE_DATE=" in lines
    uncommented = [ln for ln in lines if ln and not ln.startswith("#")]
    assert uncommented == ["GOOGLE_API_KEY="]


def test_env_example_contains_no_key_value() -> None:
    text = (ROOT / ".env.example").read_text(encoding="utf-8")
    assert not re.search(r"AIza[0-9A-Za-z_-]{20,}", text)


def test_pytest_markers_registered_and_live_excluded_by_default() -> None:
    options = _pyproject()["tool"]["pytest"]["ini_options"]
    names = {m.split(":", 1)[0].strip() for m in options["markers"]}
    assert {"live", "golden", "adversarial"} <= names
    assert "not live" in options["addopts"]


def test_tzdata_declared() -> None:
    deps = _pyproject()["project"]["dependencies"]
    assert any(re.match(r"tzdata\b", dep) for dep in deps)


def test_requires_python_and_script() -> None:
    project = _pyproject()["project"]
    assert project["requires-python"].startswith(">=3.11")
    assert project["scripts"]["sustenido-sdr"] == "sustenido_sdr.cli:main"


def test_lockfile_exists() -> None:
    assert (ROOT / "uv.lock").is_file()
