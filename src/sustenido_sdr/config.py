"""Central configuration read from `.env` and the environment (PRD §6 F01).

One `Settings` class for the whole application; environment variables win over `.env`.
Validation errors become the Portuguese messages of the F01 spec (§5) and never carry the
input values, so the Gemini key cannot leak through an error (Regra 14).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import date, datetime
from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Annotated, Any

from pydantic import (
    Field,
    SecretStr,
    StringConstraints,
    ValidationError,
    ValidationInfo,
    field_validator,
    model_validator,
)
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict

from sustenido_sdr.clock import APP_TZ, REFERENCE_DEFAULT_TIME
from sustenido_sdr.logging import register_secret

DEFAULT_ENV_FILE = ".env"

DEFAULT_CHAT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_EMBEDDING_MODEL = "gemini-embedding-001"
DEFAULT_DATA_DIR = Path("data")
DEFAULT_HISTORY_DIR = Path(".history")
# Outside the history folder: a rejected session ID must leave it without any file (Regra 15).
DEFAULT_CHAT_LOG_FILE = Path(".logs/chat.log")
# Langfuse Cloud, EU region (ADR-002; PRD §6 F16).
DEFAULT_LANGFUSE_BASE_URL = "https://cloud.langfuse.com"
DEFAULT_API_HOST = "127.0.0.1"
DEFAULT_API_PORT = 8000
MAX_TCP_PORT = 65535
# Limits from .claude/rules/limites-criticos.md (PRD §6 F12).
DEFAULT_MESSAGE_MAX_CHARS = 1000
DEFAULT_RATE_LIMIT_SESSION_PER_MINUTE = 20
DEFAULT_RATE_LIMIT_IP_PER_MINUTE = 60
# Midpoint between the best unrelated query (0.6443) and the worst policy query (0.7354) with
# gemini-embedding-001 on 2026-11-02 (F03 spec §3; measurements in the README).
DEFAULT_POLICY_MIN_SIMILARITY = 0.69

CSV_TABLES = ("products", "categories", "promotions", "customers", "orders", "order_items")
CSV_FILE_TEMPLATE = "{table}.csv"
POLICIES_PDF_NAME = "políticas_da_loja.pdf"

MISSING_KEY_MESSAGE = "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)."
INVALID_REFERENCE_DATE_MESSAGE = "REFERENCE_DATE inválida. Use AAAA-MM-DD ou AAAA-MM-DDTHH:MM."
INVALID_LLM_MODE_MESSAGE = "LLM_MODE inválido. Use gemini ou fake."
INVALID_VARIABLE_MESSAGE = "Configuração inválida em {name}. Veja .env.example."
UNREADABLE_ENV_MESSAGE = "Arquivo .env ilegível. Salve-o em UTF-8."
LANGFUSE_KEYS_TOGETHER_MESSAGE = (
    "Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example)."
)

_MISSING_KEY_ERROR = "missing_api_key"
_LANGFUSE_PAIR_ERROR = "langfuse_keys_pair"
_REFERENCE_DATE_ONLY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_REFERENCE_DATE_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}")

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class LLMMode(StrEnum):
    GEMINI = "gemini"
    FAKE = "fake"


class LogLevel(StrEnum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"


class ConfigError(Exception):
    """Invalid configuration; `message` is ready to show to the user, in Portuguese."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def parse_reference_date(raw: str) -> datetime:
    """`AAAA-MM-DD` (10:00) or `AAAA-MM-DDTHH:MM`, read in America/Campo_Grande."""
    text = raw.strip()
    if _REFERENCE_DATE_ONLY.fullmatch(text):
        return datetime.combine(date.fromisoformat(text), REFERENCE_DEFAULT_TIME, tzinfo=APP_TZ)
    if _REFERENCE_DATE_TIME.fullmatch(text):
        return datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=APP_TZ)
    raise ValueError("REFERENCE_DATE must be AAAA-MM-DD or AAAA-MM-DDTHH:MM")


class Settings(BaseSettings):
    """Validated, immutable configuration. The Gemini key is a `SecretStr`."""

    model_config = SettingsConfigDict(
        env_file=DEFAULT_ENV_FILE,
        env_file_encoding="utf-8",
        extra="ignore",
        frozen=True,
        populate_by_name=True,
        hide_input_in_errors=True,
    )

    llm_mode: LLMMode = LLMMode.GEMINI
    google_api_key: SecretStr | None = None
    chat_model: NonEmptyText = Field(default=DEFAULT_CHAT_MODEL, alias="GEMINI_CHAT_MODEL")
    embedding_model: NonEmptyText = Field(
        default=DEFAULT_EMBEDDING_MODEL, alias="GEMINI_EMBEDDING_MODEL"
    )
    reference_date: datetime | None = None
    data_dir: Path = DEFAULT_DATA_DIR
    history_dir: Path = DEFAULT_HISTORY_DIR
    api_host: NonEmptyText = DEFAULT_API_HOST
    api_port: int = Field(default=DEFAULT_API_PORT, ge=1, le=MAX_TCP_PORT)
    message_max_chars: int = Field(default=DEFAULT_MESSAGE_MAX_CHARS, ge=1)
    rate_limit_session_per_minute: int = Field(default=DEFAULT_RATE_LIMIT_SESSION_PER_MINUTE, ge=1)
    rate_limit_ip_per_minute: int = Field(default=DEFAULT_RATE_LIMIT_IP_PER_MINUTE, ge=1)
    log_level: LogLevel = LogLevel.INFO
    chat_log_file: Path = DEFAULT_CHAT_LOG_FILE
    policy_min_similarity: float = Field(
        default=DEFAULT_POLICY_MIN_SIMILARITY, ge=0.0, le=1.0, allow_inf_nan=False
    )
    # Optional tracing (F16, ADR-002): on only with both keys and `LLM_MODE=gemini`.
    langfuse_public_key: SecretStr | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_base_url: NonEmptyText = DEFAULT_LANGFUSE_BASE_URL

    @field_validator("data_dir", "history_dir", "chat_log_file", "langfuse_base_url", mode="before")
    @classmethod
    def _blank_directory_is_the_default(cls, value: object, info: ValidationInfo) -> object:
        # An empty `DATA_DIR=` would become `.`, the repository root, and a blank `HISTORY_DIR=`
        # would write session history there; a blank `CHAT_LOG_FILE=` would be a directory.
        if isinstance(value, str) and not value.strip():
            return cls.model_fields[str(info.field_name)].default
        return value

    @field_validator("llm_mode", mode="before")
    @classmethod
    def _normalize_mode(cls, value: object) -> object:
        return value.strip().lower() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def _normalize_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("google_api_key", "langfuse_public_key", "langfuse_secret_key", mode="before")
    @classmethod
    def _blank_key_is_missing(cls, value: object) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(raw, str):
            raw = raw.strip()
            return raw or None
        return value

    @field_validator("reference_date", mode="before")
    @classmethod
    def _parse_reference_date(cls, value: object) -> datetime | None:
        if value is None:
            return None
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=APP_TZ)
            return value.astimezone(APP_TZ)
        if isinstance(value, date):
            return datetime.combine(value, REFERENCE_DEFAULT_TIME, tzinfo=APP_TZ)
        if isinstance(value, str):
            if not value.strip():
                return None
            try:
                return parse_reference_date(value)
            except ValueError:
                raise PydanticCustomError("reference_date", "invalid REFERENCE_DATE") from None
        raise PydanticCustomError("reference_date", "invalid REFERENCE_DATE")

    @model_validator(mode="after")
    def _key_required_in_gemini_mode(self) -> Settings:
        if self.llm_mode is LLMMode.GEMINI and self.google_api_key is None:
            raise PydanticCustomError(_MISSING_KEY_ERROR, "GOOGLE_API_KEY is required")
        return self

    @model_validator(mode="after")
    def _langfuse_keys_come_in_pairs(self) -> Settings:
        # One key without the other is a mistake in any mode, so it shows before a mode switch.
        if (self.langfuse_public_key is None) != (self.langfuse_secret_key is None):
            raise PydanticCustomError(_LANGFUSE_PAIR_ERROR, "Langfuse keys must come in pairs")
        return self

    @property
    def tracing_enabled(self) -> bool:
        """Both Langfuse keys and the real provider: the fake mode never sends a trace."""
        return (
            self.langfuse_public_key is not None
            and self.langfuse_secret_key is not None
            and self.llm_mode is LLMMode.GEMINI
        )

    @property
    def csv_paths(self) -> Mapping[str, Path]:
        """The 6 CSV files, by table name, under `data_dir`."""
        return MappingProxyType(
            {table: self.data_dir / CSV_FILE_TEMPLATE.format(table=table) for table in CSV_TABLES}
        )

    @property
    def policies_pdf_path(self) -> Path:
        return self.data_dir / POLICIES_PDF_NAME


# Error location (field name or alias) -> environment variable named in the message.
_ENV_NAMES = {name: (field.alias or name).upper() for name, field in Settings.model_fields.items()}
_ENV_NAMES.update({value: value for value in _ENV_NAMES.values()})


def _user_message(error: ValidationError) -> str:
    """The message of the first problem, in the order of the F01 spec checks."""
    details = error.errors(include_url=False, include_context=False, include_input=False)
    for detail in details:
        if detail["type"] == _MISSING_KEY_ERROR:
            return MISSING_KEY_MESSAGE
        if detail["type"] == _LANGFUSE_PAIR_ERROR:
            return LANGFUSE_KEYS_TOGETHER_MESSAGE
        location = str(detail["loc"][0]) if detail["loc"] else ""
        name = _ENV_NAMES.get(location, location.upper())
        if name == "LLM_MODE":
            return INVALID_LLM_MODE_MESSAGE
        if name == "REFERENCE_DATE":
            return INVALID_REFERENCE_DATE_MESSAGE
        return INVALID_VARIABLE_MESSAGE.format(name=name)
    return INVALID_VARIABLE_MESSAGE.format(name="?")


def load_settings(env_file: str | Path | None = DEFAULT_ENV_FILE, **overrides: Any) -> Settings:
    """Read and validate the configuration; `env_file=None` ignores any `.env`.

    `overrides` are passed to pydantic as-is (field names), hence `Any`.
    Raises `ConfigError` with the user message; the key is registered as a log secret.
    """
    try:
        settings = Settings(_env_file=env_file, **overrides)
    except ValidationError as error:
        # Raised below, outside the `except`: the pydantic error holds the raw input, key
        # included (Regra 14), so it must not stay reachable as the cause or the context.
        message = _user_message(error)
    except UnicodeDecodeError:
        # Same reason: its `.object` is the whole `.env`, key included. PowerShell 5 writes
        # UTF-16 with `echo ... > .env`.
        message = UNREADABLE_ENV_MESSAGE
    else:
        message = None
    if message is not None:
        raise ConfigError(message) from None
    if settings.google_api_key is not None:
        register_secret(settings.google_api_key.get_secret_value())
    for langfuse_key in (settings.langfuse_public_key, settings.langfuse_secret_key):
        if langfuse_key is not None:
            register_secret(langfuse_key.get_secret_value())
    return settings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """The process-wide configuration, read once from `.env` and the environment."""
    return load_settings()
