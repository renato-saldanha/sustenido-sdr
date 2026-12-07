"""`sustenido-sdr chat` in the process: start, session, conversation and exit (CLI-* of F13).

The agent is the real one of F05 over a copy of `data/`, with scripted chat doubles (see
`chat_support`); the standard input and the outputs are the ones the contract describes. The two
tests that need a real subprocess are in `test_cli_chat_subprocess.py`.
"""

from __future__ import annotations

import logging
import re
import shutil
import warnings
from pathlib import Path

import pytest

from sustenido_sdr.cli import build_parser
from sustenido_sdr.cli import chat as chat_module
from sustenido_sdr.router import IntentRouter
from sustenido_sdr.startup import StartupError
from tests.conftest import DATA_DIR
from tests.unit.agent.doubles import RaisingChatModel
from tests.unit.chat_support import (
    ChatRunner,
    InterruptedAgent,
    ScriptedStdin,
    seed_session,
    session_lines,
    sessions_on_disk,
    stored_texts,
)

HELP_HINT = "Digite /ajuda para ver os comandos."
WELCOME = (
    "Boas-vindas à Empório da Música!",
    "Converse com a Morgana sobre preço, disponibilidade, pedidos e regras da loja.",
)
NOT_FOUND = "Não encontrei essa conversa."
MISSING_KEY = "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)."
ORDERS_CSV = "orders.csv"
DATA_MISSING = (
    f"Arquivo de dados não encontrado ou ilegível: {ORDERS_CSV}. "
    "Confira se o arquivo está na pasta de dados."
)
SESSION_ID = r"[a-z0-9]{10}"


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


@pytest.mark.parametrize("resume", [False, True], ids=["new", "resume"])
def test_the_welcome_opens_the_chat_before_the_session_line(chat: ChatRunner, resume: bool) -> None:
    args = ["--session", seed_session(chat.harness)] if resume else []

    result = chat.run(*args, lines=["/sair"])

    lines = result.stdout.splitlines()
    [match] = session_lines(result.stdout)
    assert lines[: len(WELCOME)] == list(WELCOME)
    assert lines.index(match[0]) > len(WELCOME)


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


def test_start_without_the_key_in_gemini_mode_exits_1(
    chat: ChatRunner, isolated_startup: None
) -> None:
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


def test_the_log_goes_to_the_log_file_and_the_terminal_shows_only_the_chat(
    chat: ChatRunner, isolated_startup: None
) -> None:
    # Owner's test (10-11-2026): the start warnings and the INFO lines interrupted the chat.
    result = chat.run_real()

    assert result.code == 0
    assert result.stderr == ""
    assert "Data quality" not in result.stdout
    log = chat.log_file.read_text(encoding="utf-8")
    assert "WARNING sustenido_sdr.data.quality" in log


SENTINEL_KEY = "chave-sentinela-0000000000000000"
RAW_PHONE = "(67) 99999-0123"
RAW_EMAIL = "fulano.teste@exemplo.com"


def test_the_log_file_masks_phone_email_and_key(chat: ChatRunner) -> None:
    """Zona vermelha (Regras 10, 11 and 14): the file gets the same masked lines as the terminal."""

    def logging_factory(settings: object, callbacks: object) -> object:
        logging.getLogger("tests.chat").warning(
            "phone %s email %s key %s", RAW_PHONE, RAW_EMAIL, SENTINEL_KEY
        )
        return chat.harness.agent

    result = chat.run(factory=logging_factory, lines=["/sair"], GOOGLE_API_KEY=SENTINEL_KEY)

    assert result.code == 0
    log = chat.log_file.read_text(encoding="utf-8")
    assert "phone (67) *****-0123 email f***@exemplo.com key ***" in log
    for raw in ("99999-0123", RAW_EMAIL, SENTINEL_KEY):
        assert raw not in log
        assert raw not in result.stderr


def test_a_python_warning_goes_masked_to_the_log_file_not_to_the_terminal(
    chat: ChatRunner,
) -> None:
    """F13 spec §3 (row "Log"): the terminal shows only the chat, also with the real Gemini, whose
    SDK warns on every call that the default model ignores the temperature (demo GIF, 07-12-2026).
    Zona vermelha (Regra 14): the warning goes through the same mask as the log lines.

    pytest records the warnings of each test, so an empty stderr alone would not fail the wrong
    version: the masked line in the log file is what proves the routing.
    """
    showwarning_before = warnings.showwarning

    def warning_factory(settings: object, callbacks: object) -> object:
        warnings.warn(f"library warning with {RAW_PHONE}", UserWarning, stacklevel=1)
        return chat.harness.agent

    result = chat.run(factory=warning_factory, lines=["/sair"])

    assert result.code == 0
    assert result.stderr == ""
    log = chat.log_file.read_text(encoding="utf-8")
    assert "UserWarning: library warning with (67) *****-0123" in log
    assert "99999-0123" not in log
    # The chat gives the warnings back to Python when it leaves.
    assert warnings.showwarning is showwarning_before


def test_a_warning_before_the_log_file_opens_also_goes_masked_to_it(
    chat: ChatRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review of PR #61: a warning raised while the chat starts, before the log goes to the file,
    is held and written to the file once it does, through the same mask (Regra 14)."""
    real_load_settings = chat_module.load_settings

    def warning_load_settings() -> object:
        warnings.warn(f"early warning with {RAW_PHONE}", UserWarning, stacklevel=1)
        return real_load_settings()

    monkeypatch.setattr(chat_module, "load_settings", warning_load_settings)

    result = chat.run(lines=["/sair"])

    assert result.code == 0
    assert result.stderr == ""
    log = chat.log_file.read_text(encoding="utf-8")
    assert "UserWarning: early warning with (67) *****-0123" in log
    assert "99999-0123" not in log


def test_a_warning_held_at_a_start_that_fails_is_not_lost(
    chat: ChatRunner, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Without the log file the held warning goes where warnings went before: stderr on a
    terminal, pytest's recorder here."""
    real_load_settings = chat_module.load_settings

    def warning_load_settings() -> object:
        warnings.warn("early warning", UserWarning, stacklevel=1)
        return real_load_settings()

    monkeypatch.setattr(chat_module, "load_settings", warning_load_settings)
    folder = tmp_path / "a-folder"
    folder.mkdir()

    with pytest.warns(UserWarning, match="early warning"):
        result = chat.run(lines=["/sair"], CHAT_LOG_FILE=str(folder))

    assert result.code == 1
    assert result.stderr.strip() == INVALID_LOG_FILE


def test_a_warning_held_at_a_start_that_raises_is_not_lost(
    chat: ChatRunner, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review of PR #64: an unexpected error at the start still shows the held warning, where
    warnings went before, and goes on to the last line of defence of `main`."""

    def failing_load_settings() -> object:
        warnings.warn("early warning", UserWarning, stacklevel=1)
        raise RuntimeError("unexpected failure at the start")

    monkeypatch.setattr(chat_module, "load_settings", failing_load_settings)

    with (
        pytest.warns(UserWarning, match="early warning"),
        pytest.raises(RuntimeError, match="unexpected failure at the start"),
    ):
        chat.run(lines=["/sair"])


UNEXPECTED_ERROR = "Algo deu errado na inicialização. Veja o log."
INVALID_LOG_FILE = "Configuração inválida em CHAT_LOG_FILE. Veja .env.example."


def test_an_unexpected_error_goes_to_the_log_file_not_to_the_terminal(chat: ChatRunner) -> None:
    """F13 spec §3 (rows "Log" and 16): the detail goes only to the log, which is the file."""

    def exploding(settings: object, callbacks: object) -> object:
        raise RuntimeError("falha simulada no chat")

    result = chat.run(factory=exploding, lines=["/sair"])

    assert result.code == 1
    assert result.stderr.strip() == UNEXPECTED_ERROR
    log = chat.log_file.read_text(encoding="utf-8")
    assert "Traceback" in log
    assert "RuntimeError: falha simulada no chat" in log


def test_a_log_file_that_cannot_be_opened_is_an_invalid_setting(
    chat: ChatRunner, tmp_path: Path
) -> None:
    folder = tmp_path / "a-folder"
    folder.mkdir()

    result = chat.run(lines=["/sair"], CHAT_LOG_FILE=str(folder))

    assert result.code == 1
    assert result.stderr.strip() == INVALID_LOG_FILE
    assert result.stdout == ""
    assert chat.harness.files() == []


def test_the_message_of_a_failed_start_check_is_shown_as_it_is(chat: ChatRunner) -> None:
    def failing(settings: object, callbacks: object) -> object:
        raise StartupError("A verificação X falhou.")

    result = chat.run(factory=failing, lines=["/sair"])

    assert result.code == 1
    assert result.stderr.strip() == "A verificação X falhou."
    assert result.stdout == ""


# -- the conversation ---------------------------------------------------------------------------

TYPING = "Morgana está digitando..."
ERASED_TYPING = re.compile(re.escape(TYPING) + r"\r +\r")
PROMPT = "Você: "
FAREWELL = "Até mais! 🎶"
UNKNOWN_COMMAND = "Comando desconhecido. Digite /ajuda para ver os comandos."
INSTABILITY = (
    "Estou com uma instabilidade aqui no momento. Tenta de novo em instantes ou chama a equipe "
    "no WhatsApp (67) 3321-4500."
)
INTRODUCTION_START = "Oi! Eu sou a Morgana, assistente virtual da Empório da Música."
GD20_INSTALLMENTS = "Dá pra parcelar em até 12x de R$ 183,25 sem juros."


def agent_not_called(chat: ChatRunner) -> bool:
    """No model request and no message recorded in any session."""
    return (
        chat.harness.router_model.requests == []
        and chat.harness.writer_model.requests == []
        and all(stored_texts(chat, session_id) == [] for session_id in sessions_on_disk(chat))
    )


def test_message_shows_typing_then_reply_verbatim(chat: ChatRunner) -> None:
    chat.harness.route(["chat"], 0.95)

    result = chat.run(lines=["oi", "/sair"])

    assert result.code == 0
    [match] = session_lines(result.stdout)
    [_, reply_text] = stored_texts(chat, match["id"])
    # The prompt comes before each line read, and the indicator after the first prompt.
    assert result.stdout.count(PROMPT) == 2
    assert result.stdout.index(PROMPT) < result.stdout.index(TYPING)
    # The indicator is erased on its own line, and the reply is shown as the agent wrote it.
    assert ERASED_TYPING.search(result.stdout)
    assert f"Morgana: {reply_text}\n" in result.stdout
    assert reply_text.startswith(INTRODUCTION_START)
    assert result.stdout.index(TYPING) < result.stdout.index(f"Morgana: {INTRODUCTION_START}")


def test_blank_lines_are_ignored(chat: ChatRunner) -> None:
    stdin = ScriptedStdin(["", "   ", "/sair"])

    result = chat.run(stdin=stdin)

    assert result.code == 0
    assert stdin.reads == 3  # the loop kept reading after each blank line
    assert "Morgana:" not in result.stdout
    assert TYPING not in result.stdout
    assert agent_not_called(chat)


def test_help_lists_the_three_commands(chat: ChatRunner) -> None:
    result = chat.run(lines=["/ajuda", "/sair"])

    assert result.code == 0
    lines = result.stdout.splitlines()
    assert "Comandos:" in lines
    assert "/novo  começa uma conversa nova" in lines
    assert "/sair  encerra a conversa (também Ctrl+C ou Ctrl+D)" in lines
    assert "/ajuda mostra esta ajuda" in lines
    assert agent_not_called(chat)


@pytest.mark.parametrize("command", ["/xyz", "/", "/SAIR", "/sair agora", "  /xyz  "])
def test_unknown_command(chat: ChatRunner, command: str) -> None:
    result = chat.run(lines=[command, "/sair"])

    assert result.code == 0
    assert UNKNOWN_COMMAND in result.stdout.splitlines()
    assert TYPING not in result.stdout
    assert agent_not_called(chat)


def test_commands_ignore_the_spaces_at_the_ends(chat: ChatRunner) -> None:
    result = chat.run(lines=["  /ajuda  ", "  /sair  ", "oi"])

    assert result.code == 0
    assert "Comandos:" in result.stdout.splitlines()
    assert result.stdout.splitlines()[-1] == FAREWELL
    assert agent_not_called(chat)


def test_new_command_opens_another_session(chat: ChatRunner) -> None:
    result = chat.run(lines=["/novo", "/sair"])

    assert result.code == 0
    first, second = session_lines(result.stdout)
    assert first["id"] != second["id"]
    assert sessions_on_disk(chat) == sorted([first["id"], second["id"]])


def test_messages_after_new_go_to_the_new_session(chat: ChatRunner) -> None:
    chat.harness.route(["chat"], 0.95)
    chat.harness.route(["chat"], 0.95)

    result = chat.run(lines=["oi", "/novo", "oi", "/sair"])

    first, second = session_lines(result.stdout)
    assert len(stored_texts(chat, first["id"])) == 2
    assert len(stored_texts(chat, second["id"])) == 2
    # Each session is new, so each reply opens with the introduction.
    replies = [line for line in result.stdout.splitlines() if "Morgana: " in line]
    assert len(replies) == 2
    assert all(f"Morgana: {INTRODUCTION_START}" in reply for reply in replies)


def test_exit_command_says_goodbye_and_stops_reading(chat: ChatRunner) -> None:
    stdin = ScriptedStdin(["/sair", "oi"])

    result = chat.run(stdin=stdin)

    assert result.code == 0
    assert result.stdout.splitlines()[-1] == FAREWELL
    assert stdin.reads == 1
    assert agent_not_called(chat)


def test_end_of_input_says_goodbye(chat: ChatRunner) -> None:
    chat.harness.route(["chat"], 0.95)

    result = chat.run(lines=["oi"])

    assert result.code == 0
    assert f"Morgana: {INTRODUCTION_START}" in result.stdout
    assert result.stdout.splitlines()[-1] == FAREWELL
    assert "Traceback" not in result.stderr


def test_ctrl_c_at_the_prompt_says_goodbye(chat: ChatRunner) -> None:
    result = chat.run(stdin=ScriptedStdin(["oi"], interrupt_at=0))

    assert result.code == 0
    assert result.stdout.splitlines()[-1] == FAREWELL
    assert "Traceback" not in result.stderr
    assert "KeyboardInterrupt" not in result.stderr
    assert agent_not_called(chat)


def test_ctrl_c_while_waiting_says_goodbye_and_erases_the_indicator(chat: ChatRunner) -> None:
    result = chat.run(lines=["oi"], agent=InterruptedAgent(chat.harness.agent))

    assert result.code == 0
    assert result.stdout.endswith(f"{FAREWELL}\n")
    assert ERASED_TYPING.search(result.stdout)
    assert "Morgana: " not in result.stdout.split(TYPING, 1)[1]
    assert "Traceback" not in result.stderr


def test_resume_remembers_context(chat: ChatRunner) -> None:
    session_id = seed_session(chat.harness)
    chat.harness.route(["product"], 0.9, product="Takamine GD20")
    chat.harness.draft(GD20_INSTALLMENTS)

    result = chat.run("--session", session_id, lines=["e parcela em quantas vezes?", "/sair"])

    assert result.code == 0
    [match] = session_lines(result.stdout)
    assert match["id"] == session_id
    [router_request] = chat.harness.router_model.requests
    assert "quanto custa o Takamine GD20?" in "\n".join(str(m.content) for m in router_request)
    assert f"Morgana: {GD20_INSTALLMENTS}" in result.stdout
    assert len(stored_texts(chat, session_id)) == 4


def test_unavailable_model_shows_f05_message(chat: ChatRunner) -> None:
    agent = chat.harness.with_components(router=IntentRouter(RaisingChatModel()))

    result = chat.run(lines=["quanto custa o Takamine GD20?", "/sair"], agent=agent)

    assert result.code == 0
    assert f"Morgana: {INSTABILITY}\n" in result.stdout
    after_reply = result.stdout.split(f"Morgana: {INSTABILITY}\n", 1)[1]
    assert after_reply.startswith(PROMPT)
    assert result.stdout.splitlines()[-1] == FAREWELL
    assert "Traceback" not in result.stderr
