"""Shared fixtures: isolated environment, copy of data/, sentinel key and network blocking."""

from __future__ import annotations

import os
import shutil
import socket
import subprocess
import sys
import sysconfig
import time
from dataclasses import dataclass
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"
NO_NETWORK_SITE_DIR = FIXTURES_DIR / "no_network"
LOOPBACK_ONLY_SITE_DIR = FIXTURES_DIR / "loopback_only"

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
    "POLICY_MIN_SIMILARITY",
)

# Read once, before the isolation fixture removes it; only the `live` tests use it.
REAL_GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY") or None

# Removed from the CLI subprocess environment, so the command must set UTF-8 by itself.
_SUBPROCESS_STRIPPED_VARS = {*APP_ENV_VARS, "PYTHONUTF8", "PYTHONIOENCODING", "PYTHONPATH"}
CLI_TIMEOUT_SECONDS = 60


@dataclass(frozen=True)
class CliResult:
    returncode: int
    stdout: str
    stderr: str
    elapsed: float


def cli_command(*args: str) -> list[str]:
    """The installed `sustenido-sdr` executable (falls back to `python -m sustenido_sdr`)."""
    script = shutil.which("sustenido-sdr", path=sysconfig.get_path("scripts"))
    if script is None:
        return [sys.executable, "-m", "sustenido_sdr", *args]
    return [script, *args]


def run_cli(
    cwd: Path,
    *args: str,
    block_network: bool = True,
    allow_loopback: bool = False,
    command: list[str] | None = None,
    **env: str,
) -> CliResult:
    """Run the CLI in a clean environment; stdout and stderr are decoded strictly as UTF-8.

    `allow_loopback` keeps the network blocked except for 127.0.0.1, for tests that stand in for a
    remote service with a local socket."""
    full_env = {
        name: value
        for name, value in os.environ.items()
        if name.upper() not in _SUBPROCESS_STRIPPED_VARS
    }
    if block_network:
        # The sitecustomize in that folder makes every socket connection fail (or, with
        # `allow_loopback`, every one that is not to 127.0.0.1).
        full_env["PYTHONPATH"] = str(
            LOOPBACK_ONLY_SITE_DIR if allow_loopback else NO_NETWORK_SITE_DIR
        )
    full_env.update(env)
    started = time.monotonic()
    completed = subprocess.run(
        command if command is not None else cli_command(*args),
        cwd=cwd,
        env=full_env,
        capture_output=True,
        timeout=CLI_TIMEOUT_SECONDS,
        check=False,
    )
    return CliResult(
        returncode=completed.returncode,
        stdout=completed.stdout.decode("utf-8"),
        stderr=completed.stderr.decode("utf-8"),
        elapsed=time.monotonic() - started,
    )


def secret_windows(secret: str, size: int = SECRET_WINDOW) -> list[str]:
    """Every run of `size` consecutive characters of the secret."""
    return [secret[i : i + size] for i in range(len(secret) - size + 1)]


def leaks_secret(secret: str, *texts: str) -> bool:
    """True if the secret, or any 6-character run of it, appears in any text."""
    return any(window in text for text in texts for window in secret_windows(secret))


@pytest.fixture(scope="session")
def policy_pages() -> tuple[str, ...]:
    """The text of each page of the versioned manual, extracted once (read-only)."""
    from sustenido_sdr.policies import extract_pdf_pages

    return extract_pdf_pages(DATA_DIR / "políticas_da_loja.pdf")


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
