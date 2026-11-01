"""Shared fixtures: isolated environment, copy of data/, sentinel key and network blocking."""

from __future__ import annotations

import os
import shutil
import socket
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
NO_NETWORK_SITE_DIR = FIXTURES_DIR / "no_network"

# Synthetic, never a real key (contract Prerequisites, Configuration).
SENTINEL_KEY = "TEST-SENTINEL-KEY-0123456789abcdefXYZ"
SECRET_WINDOW = 6

# Every variable the application reads; tests never inherit them from the developer's shell.
APP_ENV_VARS = (
    "GOOGLE_API_KEY",
    "LLM_MODE",
    "GEMINI_CHAT_MODEL",
    "GEMINI_EMBEDDING_MODEL",
    "REFERENCE_DATE",
    "DATA_DIR",
    "HISTORY_DIR",
    "API_HOST",
    "API_PORT",
    "MESSAGE_MAX_CHARS",
    "RATE_LIMIT_SESSION_PER_MINUTE",
    "RATE_LIMIT_IP_PER_MINUTE",
    "LOG_LEVEL",
)

# Read once, before the isolation fixture removes it; only the `live` tests use it.
REAL_GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY") or None


def secret_windows(secret: str, size: int = SECRET_WINDOW) -> list[str]:
    """Every run of `size` consecutive characters of the secret."""
    return [secret[i : i + size] for i in range(len(secret) - size + 1)]


def leaks_secret(secret: str, *texts: str) -> bool:
    """True if the secret, or any 6-character run of it, appears in any text."""
    return any(window in text for text in texts for window in secret_windows(secret))


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """No application variable from the shell and no project .env: work from a temp dir."""
    for name in APP_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def sentinel_key() -> str:
    return SENTINEL_KEY


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    """A copy of data/ under the temp dir; the versioned files are never touched."""
    target = tmp_path / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture
def network_attempts(monkeypatch: pytest.MonkeyPatch) -> list[tuple[object, ...]]:
    """Make every network access fail at once and record the attempts."""
    attempts: list[tuple[object, ...]] = []

    def refuse(*args: object, **kwargs: object) -> None:
        attempts.append(args)
        raise OSError("network access is blocked in tests")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    return attempts
