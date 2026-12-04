"""Central configuration: defaults, validation messages and secret hiding (SVC-CONFIG-*)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from sustenido_sdr.config import ConfigError, LLMMode, LogLevel, load_settings
from sustenido_sdr.logging import mask_sensitive
from tests.conftest import LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL, leaks_secret

# Oracle: messages copied from the F01 spec (section 5), not from the code.
MISSING_KEY = "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)."
INVALID_REFERENCE_DATE = "REFERENCE_DATE inválida. Use AAAA-MM-DD ou AAAA-MM-DDTHH:MM."
INVALID_LLM_MODE = "LLM_MODE inválido. Use gemini ou fake."
UNREADABLE_ENV = "Arquivo .env ilegível. Salve-o em UTF-8."
CAMPO_GRANDE = ZoneInfo("America/Campo_Grande")


def _load(monkeypatch: pytest.MonkeyPatch, **env: str):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return load_settings(env_file=None)


def _config_error(monkeypatch: pytest.MonkeyPatch, **env: str) -> ConfigError:
    with pytest.raises(ConfigError) as info:
        _load(monkeypatch, **env)
    return info.value


def test_defaults_match_prd(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _load(monkeypatch, LLM_MODE="fake")
    assert settings.llm_mode is LLMMode.FAKE
    assert (settings.api_host, settings.api_port) == ("127.0.0.1", 8000)
    assert settings.history_dir == Path(".history")
    assert settings.data_dir == Path("data")
    assert settings.chat_log_file == Path(".logs/chat.log")
    assert settings.message_max_chars == 1000
    assert settings.rate_limit_session_per_minute == 20
    assert settings.rate_limit_ip_per_minute == 60
    assert settings.chat_model == "gemini-3.5-flash-lite"
    assert settings.embedding_model == "gemini-embedding-001"
    assert settings.log_level is LogLevel.INFO
    assert settings.reference_date is None
    assert settings.google_api_key is None


def test_default_mode_is_gemini_and_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    assert str(_config_error(monkeypatch)) == MISSING_KEY


def test_gemini_mode_requires_key(monkeypatch: pytest.MonkeyPatch) -> None:
    error = _config_error(monkeypatch, LLM_MODE="gemini")
    assert error.message == MISSING_KEY


def test_blank_key_is_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    error = _config_error(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY="   ")
    assert error.message == MISSING_KEY


def test_fake_mode_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _load(monkeypatch, LLM_MODE="fake").google_api_key is None


def test_gemini_mode_with_key_is_valid(monkeypatch: pytest.MonkeyPatch, sentinel_key: str) -> None:
    settings = _load(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=f"  {sentinel_key} ")
    assert settings.google_api_key is not None
    assert settings.google_api_key.get_secret_value() == sentinel_key


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2026-10-31", datetime(2026, 10, 31, 10, 0, tzinfo=CAMPO_GRANDE)),
        ("2026-11-07T14:00", datetime(2026, 11, 7, 14, 0, tzinfo=CAMPO_GRANDE)),
    ],
)
def test_reference_date_formats(
    monkeypatch: pytest.MonkeyPatch, raw: str, expected: datetime
) -> None:
    value = _load(monkeypatch, LLM_MODE="fake", REFERENCE_DATE=raw).reference_date
    assert value == expected
    assert value.utcoffset() == timedelta(hours=-4)
    assert value.tzinfo.key == "America/Campo_Grande"


def test_blank_reference_date_is_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _load(monkeypatch, LLM_MODE="fake", REFERENCE_DATE="").reference_date is None


@pytest.mark.parametrize("raw", ["", "   "])
def test_blank_directories_use_the_defaults(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    """An empty `DATA_DIR=` would otherwise be the current directory, i.e. the repository root."""
    settings = _load(monkeypatch, LLM_MODE="fake", DATA_DIR=raw, HISTORY_DIR=raw, CHAT_LOG_FILE=raw)
    assert settings.data_dir == Path("data")
    assert settings.history_dir == Path(".history")
    assert settings.chat_log_file == Path(".logs/chat.log")


@pytest.mark.parametrize(
    "raw", ["2026-13-45", "31/10/2026", "2026-10-31T25:00", "2026-10-31T10:00-03:00"]
)
def test_reference_date_rejects_invalid(monkeypatch: pytest.MonkeyPatch, raw: str) -> None:
    error = _config_error(monkeypatch, LLM_MODE="fake", REFERENCE_DATE=raw)
    assert error.message == INVALID_REFERENCE_DATE


def test_invalid_llm_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _config_error(monkeypatch, LLM_MODE="openai").message == INVALID_LLM_MODE


@pytest.mark.parametrize(
    ("name", "raw"),
    [
        ("API_PORT", "0"),
        ("API_PORT", "70000"),
        ("MESSAGE_MAX_CHARS", "abc"),
        ("RATE_LIMIT_IP_PER_MINUTE", "0"),
        ("LOG_LEVEL", "TRACE"),
        ("GEMINI_CHAT_MODEL", "  "),
    ],
)
def test_other_invalid_variable_is_named(
    monkeypatch: pytest.MonkeyPatch, name: str, raw: str
) -> None:
    error = _config_error(monkeypatch, LLM_MODE="fake", **{name: raw})
    assert error.message == f"Configuração inválida em {name}. Veja .env.example."


def test_config_error_does_not_carry_validation_details(
    monkeypatch: pytest.MonkeyPatch, sentinel_key: str
) -> None:
    error = _config_error(
        monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key, API_PORT="abc"
    )
    assert error.__cause__ is None
    assert error.__suppress_context__ is True
    # The pydantic error keeps the raw input; it must not stay reachable as the context either.
    assert error.__context__ is None
    assert not leaks_secret(sentinel_key, str(error), repr(error))


def test_key_hidden_in_repr(monkeypatch: pytest.MonkeyPatch, sentinel_key: str) -> None:
    settings = _load(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    texts = (repr(settings), str(settings), settings.model_dump_json())
    texts += (json.dumps(settings.model_dump(mode="json")),)
    assert not leaks_secret(sentinel_key, *texts)


def test_custom_models_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _load(
        monkeypatch,
        LLM_MODE="fake",
        GEMINI_CHAT_MODEL="gemini-x",
        GEMINI_EMBEDDING_MODEL="embedding-y",
    )
    assert (settings.chat_model, settings.embedding_model) == ("gemini-x", "embedding-y")


def test_data_paths_derived_from_data_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    settings = _load(monkeypatch, LLM_MODE="fake", DATA_DIR=str(tmp_path / "dados"))
    expected_tables = ["products", "categories", "promotions", "customers", "orders", "order_items"]
    assert list(settings.csv_paths) == expected_tables
    data_dir = tmp_path / "dados"
    assert settings.csv_paths["orders"] == data_dir / "orders.csv"
    assert settings.policies_pdf_path == data_dir / "políticas_da_loja.pdf"


def test_settings_are_immutable(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _load(monkeypatch, LLM_MODE="fake")
    with pytest.raises(ValueError):
        settings.api_port = 9000  # type: ignore[misc]


def test_dotenv_file_is_read(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODE=gemini\nGOOGLE_API_KEY=\n", encoding="utf-8")
    with pytest.raises(ConfigError) as info:
        load_settings(env_file=env_file)
    assert info.value.message == MISSING_KEY


def test_dotenv_not_in_utf8_is_a_config_error_that_does_not_carry_the_file(
    tmp_path: Path, sentinel_key: str
) -> None:
    """Regras 14, 28: `echo ... > .env` in PowerShell 5 writes UTF-16. The decode error keeps the
    file bytes (the key included) in `.object`, so it must not stay reachable behind the message."""
    env_file = tmp_path / ".env"
    env_file.write_text(f"LLM_MODE=gemini\nGOOGLE_API_KEY={sentinel_key}\n", encoding="utf-16")
    with pytest.raises(ConfigError) as info:
        load_settings(env_file=env_file)
    error = info.value
    assert error.message == UNREADABLE_ENV
    assert error.__cause__ is None
    assert error.__context__ is None
    assert not leaks_secret(sentinel_key, str(error), repr(error))


def test_environment_wins_over_dotenv(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("LLM_MODE=gemini\nAPI_PORT=9001\n", encoding="utf-8")
    monkeypatch.setenv("LLM_MODE", "fake")
    settings = load_settings(env_file=env_file)
    assert settings.llm_mode is LLMMode.FAKE
    assert settings.api_port == 9001


# Oracle: the calibrated default recorded in the F03 spec (section 3) and in `.env.example`.
EXPECTED_POLICY_MIN_SIMILARITY = 0.69
INVALID_POLICY_MIN_SIMILARITY = "Configuração inválida em POLICY_MIN_SIMILARITY. Veja .env.example."


def test_policy_min_similarity_default_and_validation(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _load(monkeypatch, LLM_MODE="fake").policy_min_similarity == (
        EXPECTED_POLICY_MIN_SIMILARITY
    )
    custom = _load(monkeypatch, LLM_MODE="fake", POLICY_MIN_SIMILARITY="0.7")
    assert custom.policy_min_similarity == 0.7
    for edge in ("0", "1"):
        assert _load(monkeypatch, LLM_MODE="fake", POLICY_MIN_SIMILARITY=edge)
    for bad in ("abc", "1.5", "-0.1", "nan"):
        error = _config_error(monkeypatch, LLM_MODE="fake", POLICY_MIN_SIMILARITY=bad)
        assert error.message == INVALID_POLICY_MIN_SIMILARITY, bad


# --- F16: the Langfuse variables (F16 spec §5; PRD §6 F16). ---

LANGFUSE_KEYS_TOGETHER = (
    "Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example)."
)
BOTH_LANGFUSE_KEYS = {
    "LANGFUSE_PUBLIC_KEY": LANGFUSE_PUBLIC_SENTINEL,
    "LANGFUSE_SECRET_KEY": LANGFUSE_SECRET_SENTINEL,
}


def test_langfuse_keys_absent_is_off(monkeypatch: pytest.MonkeyPatch, sentinel_key: str) -> None:
    settings = _load(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    assert settings.langfuse_public_key is None
    assert settings.langfuse_secret_key is None
    assert settings.tracing_enabled is False


def test_blank_langfuse_keys_are_absent(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _load(monkeypatch, LLM_MODE="fake", LANGFUSE_PUBLIC_KEY="", LANGFUSE_SECRET_KEY="  ")
    assert settings.langfuse_public_key is None
    assert settings.langfuse_secret_key is None
    assert settings.tracing_enabled is False


@pytest.mark.parametrize("mode", ["fake", "gemini"])
@pytest.mark.parametrize("name", ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
def test_one_langfuse_key_is_an_error(
    monkeypatch: pytest.MonkeyPatch, sentinel_key: str, mode: str, name: str
) -> None:
    env = {"LLM_MODE": mode, "GOOGLE_API_KEY": sentinel_key, name: BOTH_LANGFUSE_KEYS[name]}
    error = _config_error(monkeypatch, **env)
    assert error.message == LANGFUSE_KEYS_TOGETHER
    assert not leaks_secret(BOTH_LANGFUSE_KEYS[name], error.message, repr(error))
    assert error.__cause__ is None
    assert error.__context__ is None


def test_missing_gemini_key_is_checked_before_the_langfuse_pair(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = _config_error(
        monkeypatch, LLM_MODE="gemini", LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL
    )
    assert error.message == MISSING_KEY


def test_tracing_enabled_needs_gemini_mode(
    monkeypatch: pytest.MonkeyPatch, sentinel_key: str
) -> None:
    assert _load(monkeypatch, LLM_MODE="fake", **BOTH_LANGFUSE_KEYS).tracing_enabled is False
    env = {"LLM_MODE": "gemini", "GOOGLE_API_KEY": sentinel_key, **BOTH_LANGFUSE_KEYS}
    gemini = _load(monkeypatch, **env)
    assert gemini.tracing_enabled is True


def test_langfuse_base_url_default_and_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _load(monkeypatch, LLM_MODE="fake").langfuse_base_url == "https://cloud.langfuse.com"
    blank = _load(monkeypatch, LLM_MODE="fake", LANGFUSE_BASE_URL="")
    assert blank.langfuse_base_url == "https://cloud.langfuse.com"
    custom = _load(monkeypatch, LLM_MODE="fake", LANGFUSE_BASE_URL="https://us.cloud.langfuse.com")
    assert custom.langfuse_base_url == "https://us.cloud.langfuse.com"


def test_langfuse_keys_are_registered_secrets_and_hidden(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    settings = _load(monkeypatch, LLM_MODE="fake", **BOTH_LANGFUSE_KEYS)
    text = f"a {LANGFUSE_PUBLIC_SENTINEL} b {LANGFUSE_SECRET_SENTINEL} c"
    assert mask_sensitive(text) == "a *** b *** c"
    assert not leaks_secret(LANGFUSE_SECRET_SENTINEL, repr(settings), str(settings))
    assert not leaks_secret(LANGFUSE_PUBLIC_SENTINEL, repr(settings), str(settings))
