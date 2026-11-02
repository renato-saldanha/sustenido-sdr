"""`sustenido-sdr chat` in the process: start, session, conversation and exit (CLI-* of F13).

The agent is the real one of F05 over a copy of `data/`, with scripted chat doubles (see
`chat_support`); the standard input and the outputs are the ones the contract describes. The two
tests that need a real subprocess are in `test_cli_chat_subprocess.py`.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from sustenido_sdr.cli import build_parser
from sustenido_sdr.startup import StartupError
from tests.conftest import DATA_DIR
from tests.unit.chat_support import SESSION_LINE_PATTERN, ChatRunner, seed_session

HELP_HINT = "Digite /ajuda para ver os comandos."
NOT_FOUND = "Não encontrei essa conversa."
MISSING_KEY = "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)."
ORDERS_CSV = "desafio_tecnico_ai_eng - orders.csv"
DATA_MISSING = (
    f"Arquivo de dados não encontrado ou ilegível: {ORDERS_CSV}. "
    "Confira se o arquivo está na pasta de dados."
)
SESSION_ID = r"[a-z0-9]{10}"


def session_lines(stdout: str) -> list[re.Match[str]]:
    matches = (re.match(SESSION_LINE_PATTERN, line) for line in stdout.splitlines())
    return [match for match in matches if match]


def test_chat_is_a_subcommand_with_the_session_and_save_options(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as raised:
        build_parser().parse_args(["chat", "--help"])

    help_text = capsys.readouterr().out
    assert raised.value.code == 0
    assert "--session ID" in help_text
    assert "--save CAMINHO.md" in help_text
    assert "uso:" in help_text


def test_new_session_line_and_help_hint(chat: ChatRunner) -> None:
    result = chat.run(lines=["/sair"])

    assert result.code == 0
    [match] = session_lines(result.stdout)
    session_id = match["id"]
    assert re.fullmatch(SESSION_ID, session_id)
    lines = result.stdout.splitlines()
    assert lines.index(HELP_HINT) == lines.index(match[0]) + 1
    assert "Traceback" not in result.stderr


def test_the_session_of_the_line_is_the_one_on_disk(chat: ChatRunner) -> None:
    result = chat.run(lines=["/sair"])

    [match] = session_lines(result.stdout)
    assert chat.harness.files() == [
        f"sessions/{match['id']}.json",
        f"sessions/{match['id']}.state.json",
    ]


def test_resume_shows_the_session_line_with_the_id_of_the_session(chat: ChatRunner) -> None:
    session_id = seed_session(chat.harness)

    result = chat.run("--session", session_id, lines=["/sair"])

    assert result.code == 0
    [match] = session_lines(result.stdout)
    assert match["id"] == session_id
    assert HELP_HINT in result.stdout.splitlines()


def test_unknown_session_exits_2_without_creating_a_file(chat: ChatRunner) -> None:
    result = chat.run("--session", "aaaaaa", lines=["/sair"])

    assert result.code == 2
    assert NOT_FOUND in result.stderr
    assert "Sessão:" not in result.stdout
    assert [name for name in chat.harness.files() if "aaaaaa" in name] == []


@pytest.mark.parametrize("session_id", ["../x", "", "a b", "k3f9a2x7qm/../../x", "x" * 65])
def test_malformed_session_exits_2_and_the_history_stays_empty(
    chat: ChatRunner, session_id: str
) -> None:
    result = chat.run("--session", session_id, lines=["/sair"])

    assert result.code == 2
    assert NOT_FOUND in result.stderr
    assert chat.harness.files() == []


def test_an_id_with_the_shape_of_an_issued_one_that_was_never_issued_is_not_found(
    chat: ChatRunner,
) -> None:
    result = chat.run("--session", "k3f9a2x7qm", lines=["/sair"])

    assert result.code == 2
    assert NOT_FOUND in result.stderr
    assert chat.harness.files() == []


def test_start_without_the_key_in_gemini_mode_exits_1(chat: ChatRunner) -> None:
    result = chat.run_real(LLM_MODE="gemini")

    assert result.code == 1
    assert MISSING_KEY in result.stderr
    assert "Sessão:" not in result.stdout
    assert chat.harness.files() == []


def test_a_data_check_that_fails_exits_1_with_its_message(
    chat: ChatRunner, tmp_path: Path, isolated_startup: None
) -> None:
    broken = tmp_path / "broken-data"
    shutil.copytree(DATA_DIR, broken)
    (broken / ORDERS_CSV).unlink()

    result = chat.run_real(DATA_DIR=str(broken))

    assert result.code == 1
    assert DATA_MISSING in result.stderr
    assert "Sessão:" not in result.stdout
    assert chat.harness.files() == []


def test_the_message_of_a_failed_start_check_is_shown_as_it_is(chat: ChatRunner) -> None:
    def failing(settings: object) -> object:
        raise StartupError("A verificação X falhou.")

    result = chat.run(factory=failing, lines=["/sair"])

    assert result.code == 1
    assert result.stderr.strip() == "A verificação X falhou."
    assert result.stdout == ""
