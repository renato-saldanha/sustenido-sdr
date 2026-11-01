"""`sustenido-sdr check` against the real Gemini API (CLI-CHECK-02, CLI-CHECK-09). Marker `live`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import REAL_GOOGLE_API_KEY, leaks_secret, run_cli

pytestmark = pytest.mark.live

MAX_SECONDS = 5


def _fail_without_showing(message: str) -> None:
    # pytest.fail with a fixed message: an assertion would print the compared values.
    pytest.fail(message, pytrace=False)


def test_check_with_valid_key_succeeds(tmp_path: Path, data_copy: Path) -> None:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("GOOGLE_API_KEY is not set: live check with a valid key skipped")
    result = run_cli(
        tmp_path,
        "check",
        block_network=False,
        LLM_MODE="gemini",
        GOOGLE_API_KEY=REAL_GOOGLE_API_KEY,
    )
    if leaks_secret(REAL_GOOGLE_API_KEY, result.stdout, result.stderr):
        _fail_without_showing("the real key (or part of it) appeared in the output")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert "Chave do Gemini: definida" in lines
    assert "Chave do Gemini: aceita" in lines
    assert lines[-1] == "Inicialização concluída."
    assert result.elapsed <= MAX_SECONDS


def test_check_with_rejected_key_exits_1(
    tmp_path: Path, data_copy: Path, sentinel_key: str
) -> None:
    result = run_cli(
        tmp_path,
        "check",
        block_network=False,
        LLM_MODE="gemini",
        LOG_LEVEL="DEBUG",
        GOOGLE_API_KEY=sentinel_key,
    )
    assert result.returncode == 1
    assert "A chave do Gemini foi recusada. Confira o valor no .env." in result.stderr
    assert not leaks_secret(sentinel_key, result.stdout, result.stderr)
