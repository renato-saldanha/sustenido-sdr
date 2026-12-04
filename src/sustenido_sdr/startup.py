"""Startup checks (PRD §6 F01): an extensible, ordered registry that fails closed.

F01 registers, in this order: provider mode, key defined, tracing (F16), data files, key accepted
(gemini mode, network) and clock. F02 and F03 append their own checks; F12 runs them in `lifespan`
and the `check` command prints one line per check. The first failure stops the sequence.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from sustenido_sdr.clock import APP_TIMEZONE_NAME, build_clock
from sustenido_sdr.config import INVALID_VARIABLE_MESSAGE, MISSING_KEY_MESSAGE, LLMMode, Settings
from sustenido_sdr.facts import format_date, format_time
from sustenido_sdr.logging import register_secret

logger = logging.getLogger(__name__)

# Validation must finish in 10 s of wall clock (PRD §6 F01; .claude/rules/limites-criticos.md).
# The clock below starts after the interpreter and the CLI imports (~0.5 s) and the process takes
# ~0.5 s to exit after a failure, and the key check can overshoot its budget by ~0.15 s (measured
# with an SDK that never gets an answer). So the F01 budgets add up to 8.4 s, not to the 10 s;
# checks added later extend the total with their own budget. Each check only sees the budgets
# registered up to itself: the key check sees 8.3 s, and the clock check, registered after it,
# completes the 8.4 s of the total. The SDK import (1.6 to 1.9 s warm, more on a cold machine)
# comes off the key check's time: with the 3 s of before, the call was left about 1.5 s, and the
# owner's first run on 10-11-2026 failed on a cold start; 8 s leave it about 6 s.
LIGHT_CHECK_BUDGET_SECONDS = 0.1
KEY_CHECK_BUDGET_SECONDS = 8.0
PDF_MAGIC = b"%PDF-"
UNICODE_REPLACEMENT_CHARACTER = "�"

DONE_LINE = "Inicialização concluída."
TRACING_ON_LINE = "Rastreamento (Langfuse): ligado"
TRACING_OFF_LINE = "Rastreamento (Langfuse): desligado"
DATA_OK_LINE = "Dados: 6 arquivos CSV e o PDF de políticas encontrados"
# The PRD sentence plus a hint; the hint brings the `á` that, with `í` and `ã`, CLI-CHECK-10 uses
# as the standard accent check (deviation from the PRD, F01 spec §3).
DATA_FILE_MESSAGE = (
    "Arquivo de dados não encontrado ou ilegível: {name}. "
    "Confira se o arquivo está na pasta de dados."
)
KEY_REJECTED_MESSAGE = "A chave do Gemini foi recusada. Confira o valor no .env."
KEY_UNVERIFIED_MESSAGE = (
    "Não consegui validar a chave do Gemini agora (sem conexão ou tempo esgotado). Tente de novo."
)
UNEXPECTED_ERROR_MESSAGE = "Algo deu errado na inicialização. Veja o log."

KeyValidator = Callable[[Settings, float], None]


class StartupError(Exception):
    """A startup check failed; `message` is ready to show to the user, in Portuguese."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class StartupContext:
    """What a check receives: the settings, the key validator and the time left."""

    settings: Settings
    key_validator: KeyValidator | None
    deadline: float
    timer: Callable[[], float] = field(default=time.monotonic)

    def remaining_seconds(self) -> float:
        return max(0.0, self.deadline - self.timer())


@dataclass(frozen=True)
class StartupCheck:
    """A named check. `run` returns its result line, or None when it does not apply."""

    name: str
    run: Callable[[StartupContext], str | None]
    budget_seconds: float = 0.0


_REGISTRY: list[StartupCheck] = []


def register_check(check: StartupCheck) -> StartupCheck:
    """Append a check; it runs after every check registered before it."""
    if any(existing.name == check.name for existing in _REGISTRY):
        raise ValueError(f"startup check {check.name!r} is already registered")
    _REGISTRY.append(check)
    return check


def registered_checks() -> tuple[StartupCheck, ...]:
    return tuple(_REGISTRY)


def run_startup_checks(
    settings: Settings,
    *,
    key_validator: KeyValidator | None = None,
    on_result: Callable[[str], None] | None = None,
    timer: Callable[[], float] = time.monotonic,
) -> list[str]:
    """Run every registered check in order and return the result lines, ending with the
    conclusion line. Raises `StartupError` on the first failure or when the budget runs out.

    `key_validator` defaults to the real Gemini check; `on_result` receives each line as soon
    as its check passes (the `check` command prints them).
    """
    if settings.google_api_key is not None:
        register_secret(settings.google_api_key.get_secret_value())
    checks = registered_checks()
    budget = sum(check.budget_seconds for check in checks)
    started = timer()
    lines: list[str] = []
    allowed = 0.0

    def report(line: str) -> None:
        lines.append(line)
        if on_result is not None:
            on_result(line)

    for check in checks:
        # The deadline a check sees counts only the budgets up to and including it. With the sum of
        # all of them, a check added later (data, policy index) would hand the key check its full
        # timeout and push the `check` past the 10 s when the Gemini never answers.
        allowed += check.budget_seconds
        context = StartupContext(settings, key_validator, deadline=started + allowed, timer=timer)
        unexpected = False
        try:
            line = check.run(context)
        except StartupError as error:
            logger.debug("Startup check failed: %s (%s)", check.name, type(error).__name__)
            raise
        except Exception:
            logger.exception("Startup check raised an unexpected error: %s", check.name)
            unexpected = True
        if unexpected:
            # The detail is in the (masked) log; raised outside the `except`, nothing else
            # keeps the original exception reachable (Regra 14).
            raise StartupError(UNEXPECTED_ERROR_MESSAGE)
        elapsed = timer() - started
        if elapsed > budget:
            logger.error(
                "Startup checks exceeded the %.2f s budget (%.2f s after %s)",
                budget,
                elapsed,
                check.name,
            )
            raise StartupError(UNEXPECTED_ERROR_MESSAGE)
        logger.debug("Startup check passed: %s (%.3f s)", check.name, elapsed)
        if line is not None:
            report(line)
    report(DONE_LINE)
    return lines


# --- F01 checks, in the order of the F01 spec (§5). ---


def _check_mode(context: StartupContext) -> str:
    return f"Modo dos provedores: {context.settings.llm_mode.value}"


def _check_key_defined(context: StartupContext) -> str:
    settings = context.settings
    if settings.llm_mode is not LLMMode.GEMINI:
        return "Chave do Gemini: não exigida no modo fake"
    if settings.google_api_key is None or not settings.google_api_key.get_secret_value().strip():
        raise StartupError(MISSING_KEY_MESSAGE)
    return "Chave do Gemini: definida"


def _check_tracing(context: StartupContext) -> str:
    # Only reads the configuration: no connection, and the keys' values are never read (F16).
    return TRACING_ON_LINE if context.settings.tracing_enabled else TRACING_OFF_LINE


def _data_file_error(path: Path) -> StartupError:
    return StartupError(DATA_FILE_MESSAGE.format(name=path.name))


def _require_utf8_text(path: Path) -> None:
    unreadable = False
    try:
        text = path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        logger.debug("Data file unreadable: %s (%s)", path.name, type(error).__name__)
        unreadable = True
    # Raised outside the `except`: a UnicodeDecodeError keeps the file bytes in `.object`, and
    # customers.csv is personal data (Regra 11), so it must not stay reachable as cause or context.
    if unreadable:
        raise _data_file_error(path)
    if UNICODE_REPLACEMENT_CHARACTER in text:
        # U+FFFD means the text went through a broken conversion before (.claude/rules/dados.md).
        logger.debug("Data file has U+FFFD: %s", path.name)
        raise _data_file_error(path)


def _require_pdf(path: Path) -> None:
    unreadable = False
    try:
        with path.open("rb") as stream:
            header = stream.read(len(PDF_MAGIC))
    except OSError as error:
        logger.debug("Data file unreadable: %s (%s)", path.name, type(error).__name__)
        unreadable = True
    # Raised outside the `except`, like `_require_utf8_text`: one pattern for every data file.
    if unreadable:
        raise _data_file_error(path)
    if header != PDF_MAGIC:
        logger.debug("Data file is not a PDF: %s", path.name)
        raise _data_file_error(path)


def _check_data_files(context: StartupContext) -> str:
    for path in context.settings.csv_paths.values():
        _require_utf8_text(path)
    _require_pdf(context.settings.policies_pdf_path)
    return DATA_OK_LINE


def _check_key_accepted(context: StartupContext) -> str | None:
    settings = context.settings
    if settings.llm_mode is not LLMMode.GEMINI:
        return None
    # Imported here: the fake mode never needs the providers module or the Gemini SDK. Both are
    # loaded before the timeout is computed, because importing them takes seconds on a cold
    # machine and that time must come off the time left for the call, not on top of it.
    import langchain_google_genai  # noqa: F401

    from sustenido_sdr import providers

    validator = context.key_validator or providers.validate_gemini_key
    timeout = min(providers.GEMINI_KEY_CHECK_TIMEOUT_SECONDS, context.remaining_seconds())
    # Raised below, outside the `except`: the original exception carries nothing the user needs
    # and must stay reachable neither as cause nor as context (Regra 14).
    failure: StartupError | None = None
    try:
        validator(settings, timeout)
    except providers.GeminiKeyRejectedError:
        failure = StartupError(KEY_REJECTED_MESSAGE)
    except providers.GeminiModelNotFoundError:
        failure = StartupError(INVALID_VARIABLE_MESSAGE.format(name="GEMINI_CHAT_MODEL"))
    except providers.GeminiUnavailableError as error:
        logger.debug("Gemini key check unavailable: %s", error)
        failure = StartupError(KEY_UNVERIFIED_MESSAGE)
    if failure is not None:
        raise failure
    return "Chave do Gemini: aceita"


def _check_clock(context: StartupContext) -> str:
    settings = context.settings
    now = build_clock(settings).now()
    if now.tzinfo is None:
        raise StartupError(UNEXPECTED_ERROR_MESSAGE)
    if settings.reference_date is not None:
        source = "REFERENCE_DATE"
    else:
        source = f"relógio do sistema, {APP_TIMEZONE_NAME}"
    return f"Relógio: {format_date(now.date())} {format_time(now.timetz())} ({source})"


register_check(StartupCheck("Modo dos provedores", _check_mode, LIGHT_CHECK_BUDGET_SECONDS))
register_check(StartupCheck("Chave definida", _check_key_defined, LIGHT_CHECK_BUDGET_SECONDS))
# No budget of its own: it only reads the configuration, so the F01 time limits stay as they were.
register_check(StartupCheck("Rastreamento", _check_tracing))
register_check(StartupCheck("Dados", _check_data_files, LIGHT_CHECK_BUDGET_SECONDS))
register_check(StartupCheck("Chave aceita", _check_key_accepted, KEY_CHECK_BUDGET_SECONDS))
register_check(StartupCheck("Relógio", _check_clock, LIGHT_CHECK_BUDGET_SECONDS))
