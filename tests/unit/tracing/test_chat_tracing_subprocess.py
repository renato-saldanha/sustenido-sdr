"""`sustenido-sdr chat` as a real process with the tracing off or refused (F16 contract).

The SDK must not be imported when the tracing is off (PRD §9 F16), which only a fresh interpreter
can show: `python -X importtime` lists every module the process imports. The network is blocked in
the subprocess, and the input is a short conversation.

Deviation from the contract text: CLI-ACTIVATION-02 and -04 forbid every `opentelemetry` module,
but `langchain-core` imports `langsmith.client` on the first model call, and that imports
`opentelemetry` and `opentelemetry.sdk` on its own, with or without F16 (verified: the report has
them in a chat that never touches `langfuse`). What proves that the tracing is off is the absence
of `langfuse`, of the OTLP exporter that only the Langfuse client builds, and of our own modules
that import them.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from tests.conftest import (
    LANGFUSE_PUBLIC_SENTINEL,
    LANGFUSE_SECRET_SENTINEL,
    SENTINEL_KEY,
    leaks_secret,
    run_cli,
)

IMPORT_LINE = re.compile(r"^import time:\s+\d+ \|\s+\d+ \|\s+(?P<module>\S+)$")
QUESTION = "quanto custa o Takamine GD20?"
LANGFUSE_KEYS_TOGETHER = (
    "Defina LANGFUSE_PUBLIC_KEY e LANGFUSE_SECRET_KEY juntas no .env (veja .env.example)."
)
OUR_SDK_MODULES = (
    "sustenido_sdr.tracing.langfuse_tracer",
    "sustenido_sdr.tracing.masking",
    "sustenido_sdr.tracing.handler",
)


def imported_modules(importtime_report: str) -> list[str]:
    return [
        m["module"] for line in importtime_report.splitlines() if (m := IMPORT_LINE.match(line))
    ]


def sdk_modules(modules: list[str]) -> list[str]:
    """The modules that only an enabled tracing brings in."""
    return [
        name
        for name in modules
        if name == "langfuse"
        or name.startswith(("langfuse.", "opentelemetry.exporter"))
        or name in OUR_SDK_MODULES
    ]


def chat_with_import_report(tmp_path: Path, history: Path, **env: str):
    return run_cli(
        tmp_path,
        command=[sys.executable, "-X", "importtime", "-m", "sustenido_sdr", "chat"],
        stdin=f"{QUESTION}\n/sair\n".encode(),
        HISTORY_DIR=str(history),
        **env,
    )


def test_no_keys_does_not_import_langfuse(tmp_path: Path, data_copy: Path) -> None:
    history = tmp_path / "history"
    history.mkdir()

    result = chat_with_import_report(tmp_path, history, LLM_MODE="fake")

    assert result.returncode == 0, result.stderr
    assert any(line.startswith("Morgana: ") for line in result.stdout.splitlines())
    modules = imported_modules(result.stderr)
    assert "sustenido_sdr.cli.chat" in modules  # the report is the one of the chat
    assert sdk_modules(modules) == []
    log = (tmp_path / ".logs" / "chat.log").read_text(encoding="utf-8")
    assert "sustenido_sdr.tracing" not in log


def test_fake_mode_with_keys_does_not_import_langfuse(tmp_path: Path, data_copy: Path) -> None:
    history = tmp_path / "history"
    history.mkdir()

    result = chat_with_import_report(
        tmp_path,
        history,
        LLM_MODE="fake",
        LANGFUSE_PUBLIC_KEY=LANGFUSE_PUBLIC_SENTINEL,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
    )

    assert result.returncode == 0, result.stderr
    assert sdk_modules(imported_modules(result.stderr)) == []
    log = (tmp_path / ".logs" / "chat.log").read_text(encoding="utf-8")
    for key in (LANGFUSE_PUBLIC_SENTINEL, LANGFUSE_SECRET_SENTINEL):
        assert not leaks_secret(key, result.stdout, result.stderr, log)


def test_one_key_in_gemini_mode_stops_the_chat_before_any_session(
    tmp_path: Path, data_copy: Path
) -> None:
    history = tmp_path / "history"
    history.mkdir()

    result = run_cli(
        tmp_path,
        "chat",
        stdin=b"/sair\n",
        LLM_MODE="gemini",
        GOOGLE_API_KEY=SENTINEL_KEY,
        LANGFUSE_SECRET_KEY=LANGFUSE_SECRET_SENTINEL,
        HISTORY_DIR=str(history),
    )

    assert result.returncode == 1
    assert LANGFUSE_KEYS_TOGETHER in result.stderr
    assert list(history.iterdir()) == []
    for key in (SENTINEL_KEY, LANGFUSE_SECRET_SENTINEL):
        assert not leaks_secret(key, result.stdout, result.stderr)
