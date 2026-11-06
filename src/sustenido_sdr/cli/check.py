"""`sustenido-sdr check`: validate configuration, key and data files, one line per check."""

from __future__ import annotations

import argparse
import sys
from typing import Any

from sustenido_sdr.catalog.checks import (
    PRODUCT_INDEX_CHECK_NAME,
    CatalogResources,
    register_catalog_checks,
)
from sustenido_sdr.config import ConfigError, load_settings
from sustenido_sdr.data.checks import register_data_checks
from sustenido_sdr.logging import configure_logging
from sustenido_sdr.policies.checks import MANUAL_CHECK_NAME, PolicyResources, register_policy_checks
from sustenido_sdr.startup import StartupError, registered_checks, run_startup_checks

EXIT_OK = 0
EXIT_FAILURE = 1

HELP = "valida a configuração, a chave do Gemini e os arquivos de dados"


def add_parser(subparsers: Any, **parser_options: Any) -> None:
    """Register the subcommand. `subparsers` is argparse's private `_SubParsersAction`."""
    parser = subparsers.add_parser("check", help=HELP, description=HELP, **parser_options)
    parser.set_defaults(handler=run)


def _print_line(line: str) -> None:
    print(line, flush=True)


def _register_policy_checks() -> None:
    # This module is a composition root: the F03 checks run after the F01 ones. The registry
    # refuses a repeated name, so a second call in the same process registers nothing.
    if all(check.name != MANUAL_CHECK_NAME for check in registered_checks()):
        register_policy_checks(PolicyResources())


def _register_catalog_checks() -> None:
    # The F06 product index check runs after the F03 ones. As with the policy checks, the guard
    # keeps a second call in the same process from registering the name twice.
    if all(check.name != PRODUCT_INDEX_CHECK_NAME for check in registered_checks()):
        register_catalog_checks(CatalogResources())


def run(args: argparse.Namespace) -> int:
    try:
        settings = load_settings()
    except ConfigError as error:
        print(error.message, file=sys.stderr)
        return EXIT_FAILURE
    configure_logging(settings)
    # The composition root adds the F02 check after the F01 ones (the data layer cannot be
    # imported by the base layer), then the F03 manual and index checks, then the F06 product index
    # check (F02, F03 and F06 specs, §5).
    register_data_checks()
    _register_policy_checks()
    _register_catalog_checks()
    try:
        run_startup_checks(settings, on_result=_print_line)
    except StartupError as error:
        print(error.message, file=sys.stderr)
        return EXIT_FAILURE
    return EXIT_OK
