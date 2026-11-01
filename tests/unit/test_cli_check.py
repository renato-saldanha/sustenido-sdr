"""`sustenido-sdr check` in a subprocess: lines, messages and exit codes (CLI-CHECK-*)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from tests.conftest import NO_NETWORK_SITE_DIR, leaks_secret, run_cli

# Oracle: lines and messages copied from the F01 spec (section 5) and the contract.
FAKE_LINES = [
    "Modo dos provedores: fake",
    "Chave do Gemini: não exigida no modo fake",
    "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
    "Inicialização concluída.",
]
DONE = "Inicialização concluída."
MISSING_KEY = "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)."
DATA_FILE_ERROR = (
    "Arquivo de dados não encontrado ou ilegível: {name}. "
    "Confira se o arquivo está na pasta de dados."
)
KEY_UNVERIFIED = (
    "Não consegui validar a chave do Gemini agora (sem conexão ou tempo esgotado). Tente de novo."
)
MAX_SECONDS = 5


def test_check_succeeds_in_fake_mode(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == FAKE_LINES
    assert result.stderr == ""
    assert result.elapsed <= MAX_SECONDS


def test_python_dash_m_entry_point(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(
        tmp_path,
        command=[sys.executable, "-m", "sustenido_sdr", "check"],
        LLM_MODE="fake",
        REFERENCE_DATE="2026-10-31",
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == FAKE_LINES


def test_check_without_key_exits_1(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="gemini")
    assert result.returncode == 1
    assert MISSING_KEY in result.stderr
    assert DONE not in result.stdout


def test_check_with_blank_key_in_dotenv_exits_1(tmp_path: Path, data_copy: Path) -> None:
    (tmp_path / ".env").write_text("LLM_MODE=gemini\nGOOGLE_API_KEY=\n", encoding="utf-8")
    result = run_cli(tmp_path, "check")
    assert result.returncode == 1
    assert MISSING_KEY in result.stderr


def test_check_with_removed_csv_exits_1(tmp_path: Path, data_copy: Path) -> None:
    (data_copy / "desafio_tecnico_ai_eng - orders.csv").unlink()
    result = run_cli(tmp_path, "check", LLM_MODE="fake")
    assert result.returncode == 1
    assert DATA_FILE_ERROR.format(name="desafio_tecnico_ai_eng - orders.csv") in result.stderr


def test_check_with_latin1_csv_exits_1(tmp_path: Path, data_copy: Path) -> None:
    products = data_copy / "desafio_tecnico_ai_eng - products.csv"
    products.write_bytes(products.read_text(encoding="utf-8").encode("latin-1"))
    result = run_cli(tmp_path, "check", LLM_MODE="fake")
    assert result.returncode == 1
    assert DATA_FILE_ERROR.format(name="desafio_tecnico_ai_eng - products.csv") in result.stderr


def test_check_invalid_reference_date_exits_1(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-13-45")
    assert result.returncode == 1
    assert "REFERENCE_DATE inválida. Use AAAA-MM-DD ou AAAA-MM-DDTHH:MM." in result.stderr


def test_key_never_in_outputs(tmp_path: Path, data_copy: Path, sentinel_key: str) -> None:
    result = run_cli(
        tmp_path, "check", LLM_MODE="gemini", LOG_LEVEL="DEBUG", GOOGLE_API_KEY=sentinel_key
    )
    assert result.returncode == 1
    assert KEY_UNVERIFIED in result.stderr
    # The log goes to stderr: the scan covers the terminal and the log at once.
    assert not leaks_secret(sentinel_key, result.stdout, result.stderr)


def test_check_with_missing_pdf_exits_1(tmp_path: Path, data_copy: Path) -> None:
    (data_copy / "políticas_da_loja.pdf").unlink()
    result = run_cli(tmp_path, "check", LLM_MODE="fake")
    assert result.returncode == 1
    assert DATA_FILE_ERROR.format(name="políticas_da_loja.pdf") in result.stderr
    # The contract (CLI-CHECK-10) checks that these three accents come out legible in UTF-8.
    for accent in "íáã":
        assert accent in result.stderr


def test_check_invalid_llm_mode_exits_1(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="openai")
    assert result.returncode == 1
    assert "LLM_MODE inválido. Use gemini ou fake." in result.stderr


def test_output_is_utf8(tmp_path: Path, data_copy: Path) -> None:
    # run_cli decodes strictly as UTF-8 with PYTHONUTF8 and PYTHONIOENCODING removed;
    # a cp1252 or cp850 byte for "ã" would raise UnicodeDecodeError here.
    result = run_cli(tmp_path, "check", LLM_MODE="fake")
    assert "não exigida" in result.stdout
    assert "concluída" in result.stdout


def test_unknown_command_exits_2_in_portuguese(tmp_path: Path) -> None:
    result = run_cli(tmp_path, "serve-everything")
    assert result.returncode == 2
    assert "Comando inválido" in result.stderr


def test_network_block_is_active_in_subprocess(tmp_path: Path) -> None:
    """Control: the subprocess really cannot open a connection."""
    script = (
        "import socket\n"
        "try:\n"
        "    socket.create_connection(('generativelanguage.googleapis.com', 443), timeout=2)\n"
        "except OSError as error:\n"
        "    print('blocked' if 'blocked in tests' in str(error) else 'other: ' + str(error))\n"
        "else:\n"
        "    print('connected')\n"
    )
    result = run_cli(tmp_path, command=[sys.executable, "-c", script])
    assert NO_NETWORK_SITE_DIR.is_dir()
    assert result.stdout.strip() == "blocked"


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_help_is_in_portuguese(tmp_path: Path, flag: str) -> None:
    result = run_cli(tmp_path, flag)
    assert result.returncode == 0
    assert "uso: sustenido-sdr" in result.stdout
    assert "check" in result.stdout
