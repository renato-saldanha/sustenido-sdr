"""`sustenido-sdr chat`: the conversation loop with Morgana, in the same process (PRD §6 F13).

The command builds the agent with the same start as the application (`start_agent`: the checks of
F01, the data, the manual and the indexes), opens or resumes a session and talks to the agent
directly, with no HTTP. Everything the customer reads comes from the agent as it is; this module
only frames it (F13 spec §5).

Red zone adjacent (Regras 10 and 15): the session is resumed only by the ID that the agent validates
(an ID it refuses creates no file), and nothing here decides what is safe to show. While the chat
runs, the (masked) log goes to `CHAT_LOG_FILE`, outside the history folder, so the terminal shows
only the conversation and the error messages (F13 spec §3, decision revised on 10-11-2026).
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, TextIO

from sustenido_sdr.cli.transcript import Transcript, TranscriptWriteError
from sustenido_sdr.clock import SystemClock
from sustenido_sdr.config import INVALID_VARIABLE_MESSAGE, ConfigError, Settings, load_settings
from sustenido_sdr.logging import configure_logging
from sustenido_sdr.startup import UNEXPECTED_ERROR_MESSAGE, StartupError

if TYPE_CHECKING:
    from sustenido_sdr.agent import Agent, AgentReply

logger = logging.getLogger(__name__)

LOG_FILE_VARIABLE = "CHAT_LOG_FILE"
EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_SESSION_NOT_FOUND = 2

CUSTOMER_PROMPT = "Você: "
REPLY_PREFIX = "Morgana: "
TYPING_TEXT = "Morgana está digitando..."
# The CLI's own frame, not a line of Morgana: she introduces herself in her first reply
# (PRD §6 F05), so the welcome only says where the customer is and what to ask.
WELCOME_LINES = (
    "Boas-vindas à Empório da Música!",
    "Converse com a Morgana sobre preço, disponibilidade, pedidos e regras da loja.",
)
SESSION_LINE = "Sessão: {id} (use --session {id} para retomar)"
HELP_HINT = "Digite /ajuda para ver os comandos."
FAREWELL = "Até mais! 🎶"
SESSION_NOT_FOUND_MESSAGE = "Não encontrei essa conversa."
UNKNOWN_COMMAND_MESSAGE = "Comando desconhecido. Digite /ajuda para ver os comandos."
TRANSCRIPT_WRITE_MESSAGE = "Não consegui gravar a transcrição em {path}."
HELP_TITLE = "Comandos:"

COMMAND_NEW = "/novo"
COMMAND_EXIT = "/sair"
COMMAND_HELP = "/ajuda"
COMMANDS = (
    (COMMAND_NEW, "começa uma conversa nova"),
    (COMMAND_EXIT, "encerra a conversa (também Ctrl+C ou Ctrl+D)"),
    (COMMAND_HELP, "mostra esta ajuda"),
)
# The erase of the typing line leaves room for the "^C" that a Unix terminal echoes on Ctrl+C.
TYPING_ERASE = "\r" + " " * (len(TYPING_TEXT) + 2) + "\r"

HELP = "conversa com a Morgana no terminal"
SESSION_OPTION_HELP = "retoma a conversa da sessão ID (a que o chat mostrou ao abrir)"
SAVE_OPTION_HELP = "grava a transcrição em Markdown em CAMINHO.md, atualizada a cada turno"

AgentFactory = Callable[[Settings], "Agent"]


def add_parser(subparsers: Any, **parser_options: Any) -> None:
    """Register the subcommand. `subparsers` is argparse's private `_SubParsersAction`."""
    parser = subparsers.add_parser("chat", help=HELP, description=HELP, **parser_options)
    parser.add_argument("--session", metavar="ID", help=SESSION_OPTION_HELP)
    parser.add_argument("--save", metavar="CAMINHO.md", help=SAVE_OPTION_HELP)
    parser.set_defaults(handler=run)


def _use_utf8_input() -> None:
    # A pipe on Windows defaults to the ANSI code page; the executable already does this for the
    # outputs (`cli.main`).
    reconfigure = getattr(sys.stdin, "reconfigure", None)
    if reconfigure is not None:
        reconfigure(encoding="utf-8", errors="replace")


def _say(text: str = "") -> None:
    print(text, flush=True)


def _show_help() -> None:
    _say(HELP_TITLE)
    width = max(len(command) for command, _ in COMMANDS) + 1
    for command, description in COMMANDS:
        _say(f"{command:<{width}}{description}")


def _ask_agent(agent: Agent, session_id: str, message: str) -> AgentReply:
    """Wait for the reply under the typing indicator, which is erased however the wait ends."""
    sys.stdout.write(TYPING_TEXT)
    sys.stdout.flush()
    try:
        return agent.reply(session_id, message)
    finally:
        sys.stdout.write(TYPING_ERASE)
        sys.stdout.flush()


def _save(transcript: Transcript | None, write: Callable[..., None], *texts: str) -> bool:
    """Update the transcript, if there is one; a failure is shown and the chat goes on."""
    if transcript is None:
        return True
    try:
        write(transcript, *texts)
    except TranscriptWriteError as error:
        print(TRANSCRIPT_WRITE_MESSAGE.format(path=error.path), file=sys.stderr, flush=True)
        return False
    return True


def _converse(agent: Agent, session_id: str, transcript: Transcript | None) -> None:
    """The loop: read a line, run a command or answer a message, until the customer leaves."""
    # A terminal echoes the Enter of the customer, so the next output starts a new line; a pipe
    # does not, and the output would continue the prompt line.
    echoes_enter = sys.stdin.isatty()
    while True:
        try:
            line = input(CUSTOMER_PROMPT)
        except (EOFError, KeyboardInterrupt):
            # Ctrl+D and Ctrl+C leave the cursor after the prompt.
            _say()
            return
        if not echoes_enter:
            _say()
        text = line.strip()
        if not text:
            continue
        if text.startswith("/"):
            if text == COMMAND_EXIT:
                return
            if text == COMMAND_HELP:
                _show_help()
            elif text == COMMAND_NEW:
                session_id = agent.open_session().session_id
                _say(SESSION_LINE.format(id=session_id))
                _save(transcript, Transcript.start_session, session_id)
            else:
                _say(UNKNOWN_COMMAND_MESSAGE)
            continue
        try:
            reply = _ask_agent(agent, session_id, line)
        except KeyboardInterrupt:
            return
        _say(f"{REPLY_PREFIX}{reply.text}")
        # The masked message the agent returns, never the typed line (Regra 10).
        _save(transcript, Transcript.add_turn, reply.customer_text, reply.text)


def _fail(message: str, code: int = EXIT_FAILURE) -> int:
    print(message, file=sys.stderr, flush=True)
    return code


def _open_log_file(settings: Settings) -> TextIO:
    """The file that gets the log while the chat runs, so the terminal shows only the chat.

    Its lines are the masked ones the terminal used to get: the mask is applied when each record
    is created (Regras 10, 11 and 14). The file is appended to and never rotated.
    """
    path = settings.chat_log_file
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.open("a", encoding="utf-8")


def run(args: argparse.Namespace, *, agent_factory: AgentFactory | None = None) -> int:
    """Run the chat; `agent_factory` builds the agent (`start_agent` unless a test passes one)."""
    _use_utf8_input()
    try:
        settings = load_settings()
    except ConfigError as error:
        return _fail(error.message)
    try:
        log_file = _open_log_file(settings)
    except OSError:
        # A path that cannot be opened is a setting problem, told like the others (F13 spec §5).
        return _fail(INVALID_VARIABLE_MESSAGE.format(name=LOG_FILE_VARIABLE))
    configure_logging(settings, stream=log_file)
    try:
        return _run_chat(args, settings, agent_factory)
    except Exception:
        # The last line of defence of `main`, taken here while the log still goes to the file, so
        # the stack stays out of the terminal (F13 spec §3, rows "Log" and 16).
        logger.exception("Unexpected error in the chat")
        return _fail(UNEXPECTED_ERROR_MESSAGE)
    finally:
        # Back to stderr before closing, so no later line is written to a closed file.
        configure_logging(settings)
        log_file.close()


def _run_chat(
    args: argparse.Namespace, settings: Settings, agent_factory: AgentFactory | None
) -> int:
    # Imported here and not at the top: the agent loads pandas and the vector indexes, and the
    # executable's `--help` and `check` must not pay for that (a test guards the import of the CLI).
    from sustenido_sdr.agent import InvalidSessionIdError, SessionNotFoundError, start_agent

    try:
        agent = (agent_factory or start_agent)(settings)
    except StartupError as error:
        return _fail(error.message)
    try:
        start = agent.open_session() if args.session is None else agent.resume_session(args.session)
    except (InvalidSessionIdError, SessionNotFoundError):
        # One message for both: for the person typing, malformed and unknown are the same problem.
        return _fail(SESSION_NOT_FOUND_MESSAGE, EXIT_SESSION_NOT_FOUND)
    transcript = None
    if args.save is not None:
        transcript = Transcript(
            args.save, reference_date=settings.reference_date, clock=SystemClock()
        )
        if not _save(transcript, Transcript.start_session, start.session_id):
            return EXIT_FAILURE
    for line in WELCOME_LINES:
        _say(line)
    _say()
    _say(SESSION_LINE.format(id=start.session_id))
    _say(HELP_HINT)
    _converse(agent, start.session_id, transcript)
    _say(FAREWELL)
    return EXIT_OK
