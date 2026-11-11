"""`sustenido-sdr chat` as a real process: the real start and the UTF-8 input and output.

Only two tests open a subprocess (the suite already goes over its 60 s). Both run the installed
executable in `LLM_MODE=fake`, with the network blocked and without `PYTHONIOENCODING` or
`PYTHONUTF8` in the environment, so the command must set UTF-8 by itself (CLI-START-01,
CLI-OUTPUT-01 and CLI-OUTPUT-02 of F13).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from tests.conftest import run_cli

SESSION_LINE = re.compile(r"^Sessão: (?P<id>\S+) \(use --session (?P=id) para retomar\)$")
HELP_HINT = "Digite /ajuda para ver os comandos."
FAREWELL = "Até mais! 🎶"
CUSTOMER_MESSAGE = "olá, tudo bem?"


def lines_in_utf8(*lines: str) -> bytes:
    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def test_chat_starts_for_real_without_api(tmp_path: Path, data_copy: Path) -> None:
    history = tmp_path / "history"
    history.mkdir()

    result = run_cli(
        tmp_path, "chat", stdin=lines_in_utf8("/sair"), LLM_MODE="fake", HISTORY_DIR=str(history)
    )

    assert result.returncode == 0, result.stderr
    lines = result.stdout.splitlines()
    [session_line] = [line for line in lines if SESSION_LINE.match(line)]
    session_id = SESSION_LINE.match(session_line)["id"]
    assert re.fullmatch(r"[a-z0-9]{10}", session_id)
    assert lines.index(HELP_HINT) == lines.index(session_line) + 1
    assert sorted(path.name for path in (history / "sessions").iterdir()) == [
        f"{session_id}.json",
        f"{session_id}.state.json",
    ]
    assert "Traceback" not in result.stderr
    # The log goes to the default file (relative to the working directory), not to the terminal.
    assert result.stderr == ""
    default_log = tmp_path / ".logs" / "chat.log"
    assert "WARNING sustenido_sdr.data.quality" in default_log.read_text(encoding="utf-8")


def test_chat_output_and_input_are_utf8(tmp_path: Path, data_copy: Path) -> None:
    history = tmp_path / "history"
    history.mkdir()

    # `run_cli` decodes both outputs strictly as UTF-8, so an output in another code page fails.
    result = run_cli(
        tmp_path,
        "chat",
        stdin=lines_in_utf8("/ajuda", CUSTOMER_MESSAGE, "/sair"),
        LLM_MODE="fake",
        HISTORY_DIR=str(history),
    )

    assert result.returncode == 0, result.stderr
    for text in ("Sessão", "Você: ", "começa", FAREWELL):
        assert text in result.stdout
    assert any(line.startswith("Morgana: ") for line in result.stdout.splitlines())
    [messages_file] = [
        path for path in (history / "sessions").iterdir() if not path.name.endswith(".state.json")
    ]
    stored = json.loads(messages_file.read_text(encoding="utf-8"))["messages"]
    assert stored[0]["text"] == CUSTOMER_MESSAGE
