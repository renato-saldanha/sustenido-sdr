"""`sustenido-sdr check` against the real Gemini API (CLI-CHECK-02, CLI-CHECK-09). Marker `live`."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import REAL_GOOGLE_API_KEY, leaks_secret, run_cli, run_cli_streaming

pytestmark = pytest.mark.live

MAX_SECONDS = 10
# The 10 s of the F01 cover its own checks, up to the clock line; the checks after it have budgets
# of their own: data 5 s (F02 spec §5), manual 3 s and index 20 s (F03 spec §3) and the product
# index 2 s (F06 spec §3).
DATA_BUDGET_SECONDS = 5
POLICY_BUDGET_SECONDS = 3 + 20
PRODUCT_INDEX_BUDGET_SECONDS = 2


def _fail_without_showing(message: str) -> None:
    # pytest.fail with a fixed message: an assertion would print the compared values.
    pytest.fail(message, pytrace=False)


def test_check_with_valid_key_succeeds(tmp_path: Path, data_copy: Path) -> None:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("GOOGLE_API_KEY is not set: live check with a valid key skipped")
    # Read in real time: the 10 s limit counts up to the clock line, the last F01 check.
    result = run_cli_streaming(
        tmp_path,
        "check",
        block_network=False,
        LLM_MODE="gemini",
        GOOGLE_API_KEY=REAL_GOOGLE_API_KEY,
    )
    printed = " ".join([line for line, _ in result.lines] + [result.stderr])
    if leaks_secret(REAL_GOOGLE_API_KEY, printed):
        _fail_without_showing("the real key (or part of it) appeared in the output")
    assert result.returncode == 0, result.stderr
    lines = [line for line, _ in result.lines]
    assert "Chave do Gemini: definida" in lines
    assert "Chave do Gemini: aceita" in lines
    assert "Manual de políticas: 25 trechos e 4 tabelas conferidas" in lines
    assert "Índice de políticas: pronto, em memória" in lines
    assert "Índice de produtos: 65 produtos, em memória" in lines
    assert lines[-1] == "Inicialização concluída."
    clock_seconds = next(seconds for line, seconds in result.lines if line.startswith("Relógio:"))
    assert clock_seconds <= MAX_SECONDS
    assert result.elapsed <= (
        MAX_SECONDS + DATA_BUDGET_SECONDS + POLICY_BUDGET_SECONDS + PRODUCT_INDEX_BUDGET_SECONDS
    )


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
