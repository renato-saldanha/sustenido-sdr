"""Shared fixtures: isolated environment, copy of data/, sentinel key and network blocking."""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import sysconfig
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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
# The two Langfuse keys are synthetic too: distinct from each other and from the Gemini one, with
# at least 20 characters (F16 contract, Configuration). No word of a field or variable name in them:
# the 6-character window scan would flag it in a `repr`.
LANGFUSE_PUBLIC_SENTINEL = "pk-lf-4F7Q9ZxW2mK8vTe1RbJ6"
LANGFUSE_SECRET_SENTINEL = "sk-lf-8T3VbN6cKdP2yLq5HsX9"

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
    "CHAT_LOG_FILE",
    "POLICY_MIN_SIMILARITY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_BASE_URL",
)

# Read once, before the isolation fixture removes it; only the `live` tests use it.
REAL_GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY") or None

# Set by `pytest-xdist` in every worker process.
XDIST_WORKER_VARIABLE = "PYTEST_XDIST_WORKER"
# Each live module keeps one call ceiling and one spacing between calls, per process (Regra 26):
# split across workers by the `-n 4` of `addopts`, both would be multiplied. The text is the one
# the F15 contract fixes.
SKIP_LIVE_IN_XDIST = (
    "the live evaluation runs in one process: use -n 0 so the call ceiling and the spacing hold"
)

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


def _cli_env(block_network: bool, allow_loopback: bool, env: dict[str, str]) -> dict[str, str]:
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
    return full_env


def run_cli(
    cwd: Path,
    *args: str,
    block_network: bool = True,
    allow_loopback: bool = False,
    command: list[str] | None = None,
    stdin: bytes | None = None,
    **env: str,
) -> CliResult:
    """Run the CLI in a clean environment; stdout and stderr are decoded strictly as UTF-8.

    `allow_loopback` keeps the network blocked except for 127.0.0.1, for tests that stand in for a
    remote service with a local socket. `stdin` is the standard input as bytes (the chat reads it);
    without it the process inherits the one of the test run."""
    started = time.monotonic()
    completed = subprocess.run(
        command if command is not None else cli_command(*args),
        cwd=cwd,
        env=_cli_env(block_network, allow_loopback, env),
        input=stdin,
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


@dataclass(frozen=True)
class StreamedCliResult:
    returncode: int
    stderr: str
    elapsed: float
    # Each stdout line with the seconds since the process started, read as it was printed.
    lines: list[tuple[str, float]] = field(default_factory=list)


def run_cli_streaming(
    cwd: Path, *args: str, block_network: bool = True, **env: str
) -> StreamedCliResult:
    """Like `run_cli`, but reads stdout line by line while the command runs, timing each line."""
    started = time.monotonic()
    process = subprocess.Popen(
        cli_command(*args),
        cwd=cwd,
        env=_cli_env(block_network, False, env),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    stderr_chunks: list[bytes] = []
    reader = threading.Thread(
        target=lambda: stderr_chunks.append(process.stderr.read()),  # type: ignore[union-attr]
        daemon=True,
    )
    reader.start()
    lines = []
    for raw in process.stdout:  # type: ignore[union-attr]
        lines.append((raw.decode("utf-8").rstrip(), time.monotonic() - started))
    returncode = process.wait(timeout=CLI_TIMEOUT_SECONDS)
    reader.join(timeout=CLI_TIMEOUT_SECONDS)
    return StreamedCliResult(
        returncode=returncode,
        stderr=b"".join(stderr_chunks).decode("utf-8"),
        elapsed=time.monotonic() - started,
        lines=lines,
    )


def secret_windows(secret: str, size: int = SECRET_WINDOW) -> list[str]:
    """Every run of `size` consecutive characters of the secret."""
    return [secret[i : i + size] for i in range(len(secret) - size + 1)]


def leaks_secret(secret: str, *texts: str) -> bool:
    """True if the secret, or any 6-character run of it, appears in any text."""
    return any(window in text for text in texts for window in secret_windows(secret))


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Inside a `pytest-xdist` worker, every `live` test is skipped with a notice (Regra 26).

    A mark, not a fixture: the skip comes before any fixture, so no agent, index or request to
    Gemini starts in a worker, and a module cannot be split between processes.
    """
    if not os.environ.get(XDIST_WORKER_VARIABLE):
        return
    skip = pytest.mark.skip(reason=SKIP_LIVE_IN_XDIST)
    for item in items:
        if item.get_closest_marker("live") is not None:
            item.add_marker(skip)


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


@pytest.fixture(autouse=True)
def restored_root_logger() -> Iterator[None]:
    """Undo, after each test, what `configure_logging` did to the root logger.

    `check` and `chat` run in-process call it: the root logger stays at their level, with the
    application's handler on a stream that pytest closes after the test. The next test then
    captured records it never asked for (`Logging error ... details suppressed`). Only the
    application's handlers go: pytest's own capture handlers are left alone.
    """
    root = logging.getLogger()
    level = root.level
    yield
    app_logging = sys.modules.get("sustenido_sdr.logging")
    if app_logging is not None:
        for handler in list(root.handlers):
            if getattr(handler, app_logging._HANDLER_MARK, False):
                root.removeHandler(handler)
                handler.close()
    root.setLevel(level)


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


class _EmbeddingsStubHandler(BaseHTTPRequestHandler):
    """Answers every embeddings request with the server's status and an error body that echoes the
    sentinel key, so a test proves the echo never reaches a message or a log."""

    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        server = self.server
        server.requests += 1  # type: ignore[attr-defined]
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        error = {
            "code": server.status,  # type: ignore[attr-defined]
            "message": f"leaked {SENTINEL_KEY}",
            "status": "STUB",
            "details": [{"reason": server.reason}] if server.reason else [],  # type: ignore[attr-defined]
        }
        body = json.dumps({"error": error}).encode()
        self.send_response(server.status)  # type: ignore[attr-defined]
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


@pytest.fixture
def embeddings_stub() -> Iterator[ThreadingHTTPServer]:
    """A local stand-in for the Gemini embeddings endpoint: set `.status` and `.reason`; it
    counts the requests in `.requests`; `base_url` is `http://host:port`."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _EmbeddingsStubHandler)
    server.status = 200  # type: ignore[attr-defined]
    server.reason = None  # type: ignore[attr-defined]
    server.requests = 0  # type: ignore[attr-defined]
    # A short poll interval: `shutdown()` waits for one, and the default is 0.5 s per test.
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
    )
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def stub_base_url(server: ThreadingHTTPServer) -> str:
    host, port = server.server_address[:2]
    return f"http://{host}:{port}"


@pytest.fixture
def langsmith_on_in_env(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """The LangSmith variables of the F16 contract, with the library's own state reset.

    `langsmith` caches the environment (`get_env_var` is an `lru_cache`) and keeps two switches that
    `langsmith.configure(enabled=...)` sets, a process-wide one and a context variable: all three
    are cleared here, so a call that an earlier test made cannot hide a missing
    `configure(enabled=False)` in the code under test.
    """
    import langsmith._internal._context as langsmith_context
    from langsmith.utils import get_env_var

    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "true")
    monkeypatch.setenv("LANGSMITH_API_KEY", "ls-synthetic-0123456789abcdef")
    monkeypatch.setattr(langsmith_context, "_GLOBAL_TRACING_ENABLED", None)
    token = langsmith_context._TRACING_ENABLED.set(None)
    get_env_var.cache_clear()
    yield
    langsmith_context._TRACING_ENABLED.reset(token)
    monkeypatch.undo()
    get_env_var.cache_clear()
