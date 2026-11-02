"""`sustenido-sdr chat`: the conversation loop with Morgana, in the same process (PRD §6 F13).

The command builds the agent with the same start as the application (`start_agent`: the checks of
F01, the data, the manual and the indexes), opens or resumes a session and talks to the agent
directly, with no HTTP. Everything the customer reads comes from the agent as it is; this module
only frames it (F13 spec §5).

Red zone adjacent (Regras 10 and 15): the session is resumed only by the ID that the agent validates
(an ID it refuses creates no file), and nothing here decides what is safe to show.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from sustenido_sdr.config import ConfigError, Settings, load_settings
from sustenido_sdr.logging import configure_logging
from sustenido_sdr.startup import StartupError

if TYPE_CHECKING:
    from sustenido_sdr.agent import Agent

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_SESSION_NOT_FOUND = 2

SESSION_LINE = "Sessão: {id} (use --session {id} para retomar)"
HELP_HINT = "Digite /ajuda para ver os comandos."
SESSION_NOT_FOUND_MESSAGE = "Não encontrei essa conversa."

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


def _fail(message: str, code: int = EXIT_FAILURE) -> int:
    print(message, file=sys.stderr, flush=True)
    return code


def run(args: argparse.Namespace, *, agent_factory: AgentFactory | None = None) -> int:
    """Run the chat; `agent_factory` builds the agent (`start_agent` unless a test passes one)."""
    # Imported here and not at the top: the agent loads pandas and the vector indexes, and the
    # executable's `--help` and `check` must not pay for that (a test guards the import of the CLI).
    from sustenido_sdr.agent import InvalidSessionIdError, SessionNotFoundError, start_agent

    _use_utf8_input()
    try:
        settings = load_settings()
    except ConfigError as error:
        return _fail(error.message)
    configure_logging(settings)
    try:
        agent = (agent_factory or start_agent)(settings)
    except StartupError as error:
        return _fail(error.message)
    try:
        start = agent.open_session() if args.session is None else agent.resume_session(args.session)
    except (InvalidSessionIdError, SessionNotFoundError):
        # One message for both: for the person typing, malformed and unknown are the same problem.
        return _fail(SESSION_NOT_FOUND_MESSAGE, EXIT_SESSION_NOT_FOUND)
    _say(SESSION_LINE.format(id=start.session_id))
    _say(HELP_HINT)
    return EXIT_OK
