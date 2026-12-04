"""`sustenido-sdr check` in a subprocess: lines, messages and exit codes (CLI-CHECK-*)."""

from __future__ import annotations

import socket
import sys
import threading
from pathlib import Path

import pytest

from sustenido_sdr import providers, startup
from sustenido_sdr.cli import build_parser, check
from tests.conftest import (
    LANGFUSE_PUBLIC_SENTINEL,
    LANGFUSE_SECRET_SENTINEL,
    NO_NETWORK_SITE_DIR,
    leaks_secret,
    run_cli,
)
from tests.unit.data.helpers import drop_column, set_cell

# Oracle: lines and messages copied from the F01 spec (section 5) and the contract.
FAKE_LINES = [
    "Modo dos provedores: fake",
    "Chave do Gemini: não exigida no modo fake",
    "Rastreamento (Langfuse): desligado",
    "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
    # F02: the data check runs after the F01 ones (F02 spec §5).
    "Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, "
    "20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)",
    # F03: the manual and index checks run after the data check (F03 spec §5).
    "Manual de políticas: 25 trechos e 4 tabelas conferidas",
    "Índice de políticas: pronto, em memória",
    # F06: the product index check runs after the F03 ones (F06 spec §5).
    "Índice de produtos: 65 produtos, em memória",
    "Inicialização concluída.",
]
QUALITY_CODES = [
    "order_total_mismatch",
    "status_stock_conflict",
    "order_with_coming_soon_product",
    "empty_category",
    "active_promotions",
    "duplicate_email",
]
# Oracle: the ids the PRD names for each anomaly (PRD §6 F02).
QUALITY_IDS = ["3, 20", "96, 130, 136", "3, 14", "6, 7, 8", "127, 121, 90, 94", "11, 43"]
DONE = "Inicialização concluída."
MISSING_KEY = "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)."
UNREADABLE_ENV = "Arquivo .env ilegível. Salve-o em UTF-8."
DATA_FILE_ERROR = (
    "Arquivo de dados não encontrado ou ilegível: {name}. "
    "Confira se o arquivo está na pasta de dados."
)
KEY_UNVERIFIED = (
    "Não consegui validar a chave do Gemini agora (sem conexão ou tempo esgotado). Tente de novo."
)
MAX_SECONDS = 10
# CLI-CHECK-01: in fake mode there is no key call, and the start keeps its 5 s.
FAKE_MODE_MAX_SECONDS = 5
# Above the 4.6 to 4.8 s of the old 3 s key budget: proves the call now gets the longer window.
MIN_WAIT_ON_SILENT_PROXY_SECONDS = 7.0


@pytest.mark.timing
def test_check_succeeds_in_fake_mode(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == FAKE_LINES
    # F02: the quality report of the data goes to the log, which is stderr; nothing else does.
    stderr_lines = result.stderr.splitlines()
    assert len(stderr_lines) == 6
    assert all(" WARNING " in line and "Data quality [" in line for line in stderr_lines)
    assert result.elapsed <= FAKE_MODE_MAX_SECONDS


def test_check_reports_data_quality_on_stderr(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    lines = result.stderr.splitlines()
    assert len(lines) == 6
    for line, code, ids in zip(lines, QUALITY_CODES, QUALITY_IDS, strict=True):
        assert "WARNING sustenido_sdr.data.quality" in line
        assert f"Data quality [{code}]" in line
        assert ids in line
    assert "ERROR" not in result.stderr
    assert "Traceback" not in result.stderr
    # No personal data of any customer, not even masked: e-mail or phone in any format.
    customers = (data_copy / "customers.csv").read_text(encoding="utf-8")
    assert "@" not in result.stderr
    for row in customers.splitlines()[1:]:
        _, name, phone, *_ = row.split(",")
        digits = "".join(char for char in phone if char.isdigit())
        assert name not in result.stderr
        assert digits not in "".join(char for char in result.stderr if char.isdigit())


def test_check_with_invalid_specs_still_succeeds(tmp_path: Path, data_copy: Path) -> None:
    set_cell(data_copy, "products", "product_id", 95, "specs", '{"top": ')
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        *FAKE_LINES[:5],
        "Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, "
        "20 pedidos e 22 itens de pedido (7 avisos de qualidade no log)",
        *FAKE_LINES[6:],
    ]
    (warning,) = [line for line in result.stderr.splitlines() if "invalid_specs_json" in line]
    assert " WARNING " in warning
    assert "95" in warning


def test_check_with_missing_column_exits_1(tmp_path: Path, data_copy: Path) -> None:
    drop_column(data_copy, "orders", "total_brl")
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 1
    assert (
        "Arquivo de dados com formato inesperado: orders.csv. "
        "Confira o cabeçalho do arquivo." in result.stderr
    )
    assert "Dados carregados" not in result.stdout
    assert DONE not in result.stdout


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


def test_check_with_utf16_dotenv_shows_a_message_not_a_traceback(
    tmp_path: Path, sentinel_key: str
) -> None:
    """A `.env` written by PowerShell 5 (`echo ... > .env`) is UTF-16."""
    (tmp_path / ".env").write_text(
        f"LLM_MODE=gemini\nGOOGLE_API_KEY={sentinel_key}\n", encoding="utf-16"
    )
    result = run_cli(tmp_path, "check")
    assert result.returncode == 1
    assert UNREADABLE_ENV in result.stderr
    assert "Traceback" not in result.stderr
    assert not leaks_secret(sentinel_key, result.stdout, result.stderr)


def test_check_with_removed_csv_exits_1(tmp_path: Path, data_copy: Path) -> None:
    (data_copy / "orders.csv").unlink()
    result = run_cli(tmp_path, "check", LLM_MODE="fake")
    assert result.returncode == 1
    assert DATA_FILE_ERROR.format(name="orders.csv") in result.stderr


def test_check_with_latin1_csv_exits_1(tmp_path: Path, data_copy: Path) -> None:
    products = data_copy / "products.csv"
    products.write_bytes(products.read_text(encoding="utf-8").encode("latin-1"))
    result = run_cli(tmp_path, "check", LLM_MODE="fake")
    assert result.returncode == 1
    assert DATA_FILE_ERROR.format(name="products.csv") in result.stderr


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


@pytest.mark.timing
def test_check_ends_within_ten_seconds_when_gemini_never_answers(
    tmp_path: Path, data_copy: Path, sentinel_key: str
) -> None:
    """The worst case of the 10 s start-up limit (PRD F01): the connection is accepted and nothing
    ever comes back. The limit is wall clock, process start and exit included."""
    silent = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    silent.bind(("127.0.0.1", 0))
    silent.listen(8)
    host, port = silent.getsockname()
    proxy = f"http://{host}:{port}"
    accepted: list[socket.socket] = []

    def accept_and_stay_silent() -> None:
        while True:
            try:
                accepted.append(silent.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept_and_stay_silent, daemon=True).start()
    try:
        result = run_cli(
            tmp_path,
            "check",
            allow_loopback=True,
            LLM_MODE="gemini",
            GOOGLE_API_KEY=sentinel_key,
            HTTPS_PROXY=proxy,
            HTTP_PROXY=proxy,
            NO_PROXY="",
        )
    finally:
        silent.close()
        for connection in accepted:
            connection.close()
    assert result.returncode == 1
    assert KEY_UNVERIFIED in result.stderr
    # Without this the test could pass because the SDK ignored the proxy and failed fast.
    assert accepted, "the SDK never reached the silent proxy"
    assert MIN_WAIT_ON_SILENT_PROXY_SECONDS <= result.elapsed <= MAX_SECONDS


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


def test_loopback_only_block_keeps_loopback_and_refuses_the_rest(tmp_path: Path) -> None:
    """Control: the stand-in server is reachable, a real host is not."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    script = (
        "import socket\n"
        f"socket.create_connection(('127.0.0.1', {port}), timeout=2).close()\n"
        "print('loopback ok')\n"
        "try:\n"
        "    socket.create_connection(('generativelanguage.googleapis.com', 443), timeout=2)\n"
        "except OSError as error:\n"
        "    print('blocked' if 'blocked in tests' in str(error) else 'other: ' + str(error))\n"
        "else:\n"
        "    print('connected')\n"
    )
    try:
        result = run_cli(tmp_path, command=[sys.executable, "-c", script], allow_loopback=True)
    finally:
        listener.close()
    assert result.stdout.split() == ["loopback", "ok", "blocked"]


@pytest.mark.parametrize("flag", ["--help", "-h"])
def test_help_is_in_portuguese(tmp_path: Path, flag: str) -> None:
    result = run_cli(tmp_path, flag)
    assert result.returncode == 0
    assert "uso: sustenido-sdr" in result.stdout
    assert "check" in result.stdout


# --- F16: the tracing line of the `check` (CLI-ACTIVATION-01, 03, 05, 07 and 08). ---

TRACING_OFF = "Rastreamento (Langfuse): desligado"
TRACING_ON = "Rastreamento (Langfuse): ligado"
LANGFUSE_KEYS_TOGETHER = (
    "Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example)."
)
F01_CHECK_COUNT = 6


def test_check_tracing_line_is_off_without_keys_right_after_the_key_line(
    tmp_path: Path, data_copy: Path
) -> None:
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    assert lines[lines.index("Chave do Gemini: não exigida no modo fake") + 1] == TRACING_OFF


def test_check_with_both_keys_in_fake_mode_is_off(tmp_path: Path, data_copy: Path) -> None:
    result = run_cli(
        tmp_path,
        "check",
        LLM_MODE="fake",
        REFERENCE_DATE="2026-10-31",
        LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
    )
    assert result.returncode == 0, result.stderr
    assert TRACING_OFF in result.stdout.splitlines()
    for key in (LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL):
        assert not leaks_secret(key, result.stdout, result.stderr)


def test_check_with_one_langfuse_key_exits_1_with_no_check_line(
    tmp_path: Path, data_copy: Path
) -> None:
    result = run_cli(
        tmp_path, "check", LLM_MODE="fake", LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL
    )
    assert result.returncode == 1
    assert LANGFUSE_KEYS_TOGETHER in result.stderr
    assert result.stdout == ""
    assert not leaks_secret(LANGFUSE_PUBLIC_SENTINEL, result.stdout, result.stderr)


def test_check_with_blank_langfuse_keys_in_dotenv_is_off(tmp_path: Path, data_copy: Path) -> None:
    (tmp_path / ".env").write_text("LANGFUSE_PUBLIC_KEY=\nLANGFUSE_SECRET_KEY=\n", encoding="utf-8")
    result = run_cli(tmp_path, "check", LLM_MODE="fake", REFERENCE_DATE="2026-10-31")
    assert result.returncode == 0, result.stderr
    assert TRACING_OFF in result.stdout.splitlines()
    assert LANGFUSE_KEYS_TOGETHER not in result.stderr


def test_check_with_both_keys_in_gemini_mode_says_on_without_network_or_key_values(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    data_copy: Path,
    sentinel_key: str,
    network_attempts: list[tuple[object, ...]],
) -> None:
    # The registry holds only the F01 checks, and the key check of F01 is a double that accepts
    # the key without a network (contract, `check` in the same process).
    monkeypatch.setattr(startup, "_REGISTRY", list(startup._REGISTRY[:F01_CHECK_COUNT]))
    monkeypatch.setattr(providers, "validate_gemini_key", lambda settings, timeout: None)
    monkeypatch.setattr(check, "register_data_checks", lambda: None)
    monkeypatch.setattr(check, "_register_policy_checks", lambda: None)
    monkeypatch.setattr(check, "_register_catalog_checks", lambda: None)
    for name, value in {
        "LLM_MODE": "gemini",
        "GOOGLE_API_KEY": sentinel_key,
        "LANGFUSE_PUBLIC_KEY": LANGFUSE_PUBLIC_SENTINEL,
        "LANGFUSE_SECRET_KEY": LANGFUSE_SECRET_SENTINEL,
        "LOG_LEVEL": "DEBUG",
        "DATA_DIR": str(data_copy),
        "REFERENCE_DATE": "2026-10-31",
    }.items():
        monkeypatch.setenv(name, value)
    code = check.run(build_parser().parse_args(["check"]))
    captured = capsys.readouterr()
    assert code == 0, captured.err
    lines = captured.out.splitlines()
    assert lines[lines.index("Chave do Gemini: definida") + 1] == TRACING_ON
    assert network_attempts == []
    for key in (sentinel_key, LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL):
        assert not leaks_secret(key, captured.out, captured.err)
