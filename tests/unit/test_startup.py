"""Startup checks: order, data files, key check outcomes and the 10 s budget (SVC-STARTUP-*)."""

from __future__ import annotations

import re
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from sustenido_sdr import startup
from sustenido_sdr.config import ConfigError, Settings, load_settings
from sustenido_sdr.providers import (
    GeminiKeyRejectedError,
    GeminiModelNotFoundError,
    GeminiUnavailableError,
)
from sustenido_sdr.startup import (
    StartupCheck,
    StartupContext,
    StartupError,
    register_check,
    run_startup_checks,
)
from tests.conftest import (
    LANGFUSE_PUBLIC_SENTINEL,
    LANGFUSE_SECRET_SENTINEL,
    leaks_secret,
    run_cli,
)

# Oracle: lines and messages copied from the F01 spec (section 5).
FAKE_LINES = [
    "Modo dos provedores: fake",
    "Chave do Gemini: não exigida no modo fake",
    "Rastreamento (Langfuse): desligado",
    "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
    "Inicialização concluída.",
]
GEMINI_LINES = [
    "Modo dos provedores: gemini",
    "Chave do Gemini: definida",
    "Rastreamento (Langfuse): desligado",
    "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
    "Chave do Gemini: aceita",
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
    "Inicialização concluída.",
]
CSV_NAMES = [
    f"{table}.csv"
    for table in ("products", "categories", "promotions", "customers", "orders", "order_items")
]
PDF_NAME = "políticas_da_loja.pdf"
DATA_FILE_ERROR = (
    "Arquivo de dados não encontrado ou ilegível: {name}. "
    "Confira se o arquivo está na pasta de dados."
)
KEY_REJECTED = "A chave do Gemini foi recusada. Confira o valor no .env."
KEY_UNVERIFIED = (
    "Não consegui validar a chave do Gemini agora (sem conexão ou tempo esgotado). Tente de novo."
)
UNEXPECTED = "Algo deu errado na inicialização. Veja o log."
STARTUP_BUDGET_SECONDS = 10


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Checks registered by a test do not leak into the others."""
    monkeypatch.setattr(startup, "_REGISTRY", list(startup._REGISTRY))


def _settings(monkeypatch: pytest.MonkeyPatch, data_dir: Path, **env: str) -> Settings:
    monkeypatch.setenv("DATA_DIR", str(data_dir))
    monkeypatch.setenv("REFERENCE_DATE", "2026-10-31")
    monkeypatch.setenv("LLM_MODE", "fake")
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return load_settings(env_file=None)


def _must_not_run(settings: Settings, timeout: float) -> None:
    raise AssertionError("the key validator must not run here")


def _accept(settings: Settings, timeout: float) -> None:
    return None


def _raising(error: Exception) -> Callable[[Settings, float], None]:
    def validator(settings: Settings, timeout: float) -> None:
        raise error

    return validator


def _startup_error(settings: Settings, **kwargs: object) -> StartupError:
    with pytest.raises(StartupError) as info:
        run_startup_checks(settings, **kwargs)  # type: ignore[arg-type]
    return info.value


def _assert_no_original_exception(error: StartupError) -> None:
    """Regra 14: the exception behind a startup failure can hold the key or a response."""
    assert error.__cause__ is None
    assert error.__context__ is None


def test_all_checks_pass_in_fake_mode(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    settings = _settings(monkeypatch, data_copy)
    assert run_startup_checks(settings, key_validator=_must_not_run) == FAKE_LINES


def test_gemini_mode_lines_with_accepted_key(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    calls: list[float] = []

    def accept(settings: Settings, timeout: float) -> None:
        calls.append(timeout)

    settings = _settings(monkeypatch, data_copy, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    assert run_startup_checks(settings, key_validator=accept) == GEMINI_LINES
    assert len(calls) == 1
    assert 0 < calls[0] <= 8


def test_system_clock_line(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    settings = _settings(monkeypatch, data_copy, REFERENCE_DATE="")
    clock_line = run_startup_checks(settings)[-2]
    assert re.fullmatch(
        r"Relógio: \d{2}/\d{2}/\d{4} \d{2}:\d{2} \(relógio do sistema, America/Campo_Grande\)",
        clock_line,
    )


@pytest.mark.parametrize("name", CSV_NAMES)
def test_missing_csv_names_file(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, name: str
) -> None:
    (data_copy / name).unlink()
    error = _startup_error(_settings(monkeypatch, data_copy))
    assert error.message == DATA_FILE_ERROR.format(name=name)
    _assert_no_original_exception(error)


def test_missing_data_dir_names_first_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    error = _startup_error(_settings(monkeypatch, tmp_path / "sem_dados"))
    assert error.message == DATA_FILE_ERROR.format(name=CSV_NAMES[0])


def test_non_utf8_csv_names_file(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    products = data_copy / CSV_NAMES[0]
    text = products.read_text(encoding="utf-8")
    latin1 = text.encode("latin-1")
    assert latin1 != text.encode("utf-8"), "control: the file must have non-ASCII characters"
    products.write_bytes(latin1)
    error = _startup_error(_settings(monkeypatch, data_copy))
    assert error.message == DATA_FILE_ERROR.format(name=CSV_NAMES[0])
    # The decode error keeps the file bytes in `.object`; customers.csv is personal data (Regra 11).
    _assert_no_original_exception(error)


def test_csv_with_replacement_character_names_file(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path
) -> None:
    orders = data_copy / CSV_NAMES[4]
    orders.write_text(orders.read_text(encoding="utf-8") + "Jo�o\n", encoding="utf-8")
    error = _startup_error(_settings(monkeypatch, data_copy))
    assert error.message == DATA_FILE_ERROR.format(name=CSV_NAMES[4])


def test_missing_or_invalid_pdf_names_file(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path
) -> None:
    pdf = data_copy / PDF_NAME
    expected = DATA_FILE_ERROR.format(name=PDF_NAME)
    pdf.write_bytes(b"isto nao e um PDF")
    assert _startup_error(_settings(monkeypatch, data_copy)).message == expected
    pdf.unlink()
    error = _startup_error(_settings(monkeypatch, data_copy))
    assert error.message == expected
    _assert_no_original_exception(error)


def test_rejected_key_message(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    settings = _settings(monkeypatch, data_copy, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    error = _startup_error(settings, key_validator=_raising(GeminiKeyRejectedError("HTTP 400")))
    assert error.message == KEY_REJECTED
    _assert_no_original_exception(error)


def test_network_failure_message(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    settings = _settings(monkeypatch, data_copy, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    error = _startup_error(settings, key_validator=_raising(GeminiUnavailableError("offline")))
    assert error.message == KEY_UNVERIFIED
    _assert_no_original_exception(error)


def test_unknown_chat_model_message(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    settings = _settings(monkeypatch, data_copy, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    error = _startup_error(settings, key_validator=_raising(GeminiModelNotFoundError("HTTP 404")))
    assert error.message == "Configuração inválida em GEMINI_CHAT_MODEL. Veja .env.example."
    _assert_no_original_exception(error)


def test_first_failure_stops_the_sequence(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    (data_copy / PDF_NAME).unlink()
    settings = _settings(monkeypatch, data_copy, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    reported: list[str] = []
    _startup_error(settings, key_validator=_must_not_run, on_result=reported.append)
    assert reported == GEMINI_LINES[:3]


def test_checks_run_in_registration_order(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    register_check(StartupCheck(name="Índice", run=lambda context: "Índice: pronto"))
    lines = run_startup_checks(_settings(monkeypatch, data_copy))
    assert lines == [*FAKE_LINES[:-1], "Índice: pronto", FAKE_LINES[-1]]


def test_duplicate_check_name_is_refused() -> None:
    register_check(StartupCheck(name="Catálogo", run=lambda context: None))
    with pytest.raises(ValueError):
        register_check(StartupCheck(name="Catálogo", run=lambda context: None))


def test_check_receives_settings_in_context(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path
) -> None:
    seen: list[StartupContext] = []

    def record(context: StartupContext) -> None:
        seen.append(context)

    register_check(StartupCheck(name="Registro", run=record))
    settings = _settings(monkeypatch, data_copy)
    run_startup_checks(settings)
    assert seen[0].settings is settings
    assert 0 < seen[0].remaining_seconds() <= STARTUP_BUDGET_SECONDS


def test_unexpected_error_fails_closed(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    def explode(context: StartupContext) -> str:
        raise RuntimeError("boom")

    register_check(StartupCheck(name="Explode", run=explode))
    error = _startup_error(_settings(monkeypatch, data_copy))
    assert error.message == UNEXPECTED
    _assert_no_original_exception(error)


def test_sdk_is_imported_before_the_key_timeout_is_computed(
    tmp_path: Path, data_copy: Path, sentinel_key: str
) -> None:
    """Importing the SDK takes seconds on a cold machine; that time must come off the timeout."""
    code = "\n".join(
        [
            "import sys",
            "from sustenido_sdr.config import load_settings",
            "from sustenido_sdr.startup import run_startup_checks",
            "seen = []",
            "def validator(settings, timeout):",
            "    seen.append('langchain_google_genai' in sys.modules)",
            "run_startup_checks(load_settings(env_file=None), key_validator=validator)",
            "print(seen)",
        ]
    )
    result = run_cli(
        tmp_path,
        command=[sys.executable, "-c", code],
        LLM_MODE="gemini",
        GOOGLE_API_KEY=sentinel_key,
        DATA_DIR=str(data_copy),
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "[True]"


@pytest.mark.timing
def test_startup_within_ten_seconds(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    settings = _settings(monkeypatch, data_copy)
    started = time.monotonic()
    run_startup_checks(settings)
    assert time.monotonic() - started < STARTUP_BUDGET_SECONDS


def test_each_check_deadline_counts_only_the_budgets_up_to_it(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path
) -> None:
    """A check registered later must not give the earlier ones more time: the key check would
    then wait its full timeout and the whole `check` would pass the 10 s of PRD §6 F01."""
    deadlines: dict[str, float] = {}

    def record(name: str) -> Callable[[startup.StartupContext], None]:
        def run(context: startup.StartupContext) -> None:
            deadlines[name] = context.deadline

        return run

    monkeypatch.setattr(
        startup,
        "_REGISTRY",
        [
            StartupCheck("primeira", record("primeira"), 1.0),
            StartupCheck("segunda", record("segunda"), 2.0),
            StartupCheck("terceira", record("terceira"), 20.0),
        ],
    )
    run_startup_checks(_settings(monkeypatch, data_copy), timer=lambda: 0.0)
    assert deadlines == {"primeira": 1.0, "segunda": 3.0, "terceira": 23.0}


def test_key_timeout_ignores_the_budget_of_checks_registered_after_it(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    """The guarantee behind the deadlines: a later check with a big budget (the policy index)
    must not widen the timeout the key validator receives."""
    now = [0.0]

    def spend_one_and_a_half_seconds(context: startup.StartupContext) -> None:
        now[0] += 1.5  # stands for the SDK import, which comes off the time left for the call

    registry = list(startup._REGISTRY)
    key_position = [check.name for check in registry].index("Chave aceita")
    registry.insert(key_position, StartupCheck("Import", spend_one_and_a_half_seconds, 0.0))
    registry.append(StartupCheck("Índice", lambda context: None, 20.0))
    monkeypatch.setattr(startup, "_REGISTRY", registry)
    timeouts: list[float] = []

    def validator(settings: Settings, timeout: float) -> None:
        timeouts.append(timeout)

    settings = _settings(monkeypatch, data_copy, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    run_startup_checks(settings, key_validator=validator, timer=lambda: now[0])
    # Oracle from the F01 budgets alone: three light checks (0.1 s each) plus the key (8 s) is
    # 8.3 s, minus the 1.5 s already spent. With the sum of every budget it would be the full 8 s.
    # With the 3 s of before, a cold SDK import left the call about 1.5 s (owner, 10-11-2026).
    assert timeouts == [pytest.approx(8.3 - 1.5)]


def test_budget_exceeded_fails_closed(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    ticks = iter(range(0, 1000, 2))  # each reading of the timer is 2 s later

    settings = _settings(monkeypatch, data_copy)
    error = _startup_error(settings, timer=lambda: float(next(ticks)))
    assert error.message == UNEXPECTED


# --- F16: the tracing line and the pair of Langfuse keys (PRD §6 F16; F16 spec §5). ---

TRACING_ON = "Rastreamento (Langfuse): ligado"
TRACING_OFF = "Rastreamento (Langfuse): desligado"
LANGFUSE_KEYS_TOGETHER = (
    "Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example)."
)


def test_tracing_line_is_on_with_both_keys_in_gemini_mode(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path, sentinel_key: str
) -> None:
    settings = _settings(
        monkeypatch,
        data_copy,
        LLM_MODE="gemini",
        GOOGLE_API_KEY=sentinel_key,
        LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
    )
    lines = run_startup_checks(settings, key_validator=_accept)
    assert lines[1:3] == ["Chave do Gemini: definida", TRACING_ON]
    assert not any(
        leaks_secret(key, line)
        for key in (LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL)
        for line in lines
    )


def test_tracing_line_is_off_without_keys_and_in_fake_mode(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path
) -> None:
    assert run_startup_checks(_settings(monkeypatch, data_copy))[2] == TRACING_OFF
    both_keys = _settings(
        monkeypatch,
        data_copy,
        LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
    )
    assert run_startup_checks(both_keys)[2] == TRACING_OFF


def test_tracing_check_opens_no_connection(
    monkeypatch: pytest.MonkeyPatch,
    data_copy: Path,
    sentinel_key: str,
    network_attempts: list[tuple[object, ...]],
) -> None:
    settings = _settings(
        monkeypatch,
        data_copy,
        LLM_MODE="gemini",
        GOOGLE_API_KEY=sentinel_key,
        LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
    )
    run_startup_checks(settings, key_validator=_accept)
    assert network_attempts == []


def test_one_langfuse_key_stops_the_start_before_any_check(
    monkeypatch: pytest.MonkeyPatch, data_copy: Path
) -> None:
    with pytest.raises(ConfigError) as info:
        _settings(monkeypatch, data_copy, LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL)
    assert info.value.message == LANGFUSE_KEYS_TOGETHER
