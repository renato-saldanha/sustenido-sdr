"""The `sustenido-sdr` executable (PRD §6 F01): subcommands over argparse.

F01 ships `check` and F13 `chat`; F12 adds `serve`. Output is UTF-8 in any terminal, and
user-facing text (help and errors) is in Portuguese.
"""

from __future__ import annotations

import argparse
import logging
import sys
from collections.abc import Sequence
from typing import NoReturn

from sustenido_sdr.cli import chat, check
from sustenido_sdr.logging import configure_logging
from sustenido_sdr.startup import UNEXPECTED_ERROR_MESSAGE

EXIT_USAGE = 2
PROG = "sustenido-sdr"
DESCRIPTION = "Sustenido SDR: a Morgana, atendente virtual da Empório da Música."
USAGE_ERROR_MESSAGE = f"Comando inválido. Use {PROG} --help para ver os comandos.\n"

logger = logging.getLogger(__name__)


class _HelpFormatter(argparse.HelpFormatter):
    def add_usage(self, usage, actions, groups, prefix=None):  # type: ignore[no-untyped-def]
        return super().add_usage(usage, actions, groups, "uso: " if prefix is None else prefix)


class _Parser(argparse.ArgumentParser):
    def __init__(self, *args: object, **kwargs: object) -> None:
        kwargs.setdefault("formatter_class", _HelpFormatter)
        kwargs["add_help"] = False
        super().__init__(*args, **kwargs)  # type: ignore[arg-type]
        # argparse names its option group in English; there is no public setter.
        self._optionals.title = "opções"
        self.add_argument("-h", "--help", action="help", help="mostra esta ajuda e sai")

    def error(self, message: str) -> NoReturn:
        # argparse's own message is in English; the detail stays out of the terminal.
        self.print_usage(sys.stderr)
        self.exit(EXIT_USAGE, USAGE_ERROR_MESSAGE)


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog=PROG, description=DESCRIPTION)
    subparsers = parser.add_subparsers(
        dest="command", title="comandos", metavar="<comando>", parser_class=_Parser
    )
    check.add_parser(subparsers)
    chat.add_parser(subparsers)
    return parser


def _use_utf8_output() -> None:
    # Pipes and redirected output on Windows default to the ANSI code page.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    _use_utf8_output()
    configure_logging()
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help(sys.stderr)
        return EXIT_USAGE
    try:
        return int(args.handler(args))
    except Exception:
        # Last line of defence: the detail goes to the masked log, never raw to the terminal.
        logger.exception("Unexpected error in %s %s", PROG, args.command)
        print(UNEXPECTED_ERROR_MESSAGE, file=sys.stderr)
        return check.EXIT_FAILURE
