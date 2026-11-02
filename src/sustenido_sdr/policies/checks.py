"""Startup checks of the policies: the manual and the index (F03 spec §3, §5).

Two checks, registered after the F01 ones: "Manual de políticas" (local, 3 s budget) and "Índice de
políticas" (20 s budget, never above the 30 s of the PRD). Registering is explicit
(`register_policy_checks`, called by the `check` command and later by the F12 `lifespan`) and
importing this module does nothing: registering at import would change the output of `check`
and the global registry depending on the import order of the tests.

The result (manual and index) goes into a `PolicyResources` passed in by the caller, so the F12
`lifespan` keeps what the checks built.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from sustenido_sdr.config import INVALID_VARIABLE_MESSAGE, Settings
from sustenido_sdr.policies.extraction import PolicyManualError, extract_pdf_pages
from sustenido_sdr.policies.index import (
    EmbeddingError,
    EmbeddingKeyRejectedError,
    EmbeddingModelError,
    PolicyIndex,
    build_policy_index,
)
from sustenido_sdr.policies.manual import PolicyManual, parse_policy_manual
from sustenido_sdr.startup import (
    KEY_REJECTED_MESSAGE,
    UNEXPECTED_ERROR_MESSAGE,
    StartupCheck,
    StartupContext,
    StartupError,
    register_check,
)

if TYPE_CHECKING:
    from langchain_core.embeddings import Embeddings

logger = logging.getLogger(__name__)

MANUAL_CHECK_NAME = "Manual de políticas"
INDEX_CHECK_NAME = "Índice de políticas"
# Limits from .claude/rules/limites-criticos.md (PRD §6 F03, F12): data and indexes in 30 s.
POLICY_MANUAL_BUDGET_SECONDS = 3.0
POLICY_INDEX_BUDGET_SECONDS = 20.0
POLICY_INDEX_MAX_SECONDS = 30.0
EMBEDDING_CALL_TIMEOUT_SECONDS = 15.0
EMBEDDING_RETRY_WAITS_SECONDS = (1.0, 2.0)

TABLES_CHECKED = 4
INDEX_UNAVAILABLE_MESSAGE = (
    "Não consegui montar o índice de políticas agora "
    "(sem conexão ou tempo esgotado). Tente de novo."
)
EMBEDDING_MODEL_VARIABLE = "GEMINI_EMBEDDING_MODEL"

ExtractPages = Callable[[Path], Sequence[str]]
EmbeddingsFactory = Callable[[Settings], "Embeddings"]
Sleep = Callable[[float], None]


@dataclass
class PolicyResources:
    """What the checks built, filled in as they pass (the F12 `lifespan` reads it)."""

    manual: PolicyManual | None = None
    index: PolicyIndex | None = None


@dataclass
class _Attempt:
    """The outcome of one build of the index: an index, a typed error or an unexpected failure."""

    index: PolicyIndex | None = None
    error: EmbeddingError | None = None
    unexpected: bool = False
    timed_out: bool = False


def _build_with_deadline(
    manual: PolicyManual, embeddings: Embeddings, min_similarity: float, timeout: float
) -> _Attempt:
    """Build the index on a daemon thread and give up after `timeout`.

    A `ThreadPoolExecutor` would be joined at interpreter exit and hold the process; the
    LangChain Gemini integration passes no per-call timeout to the embeddings. A hung daemon
    thread does not stop the process from exiting with code 1.
    """
    attempt = _Attempt()

    def work() -> None:
        try:
            attempt.index = build_policy_index(manual, embeddings, min_similarity=min_similarity)
        except EmbeddingError as error:
            attempt.error = error
        except Exception:
            logger.exception("Policy index build raised an unexpected error")
            attempt.unexpected = True

    thread = threading.Thread(target=work, name="policy-index-build", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        attempt.timed_out = True
    return attempt


def _manual_check(resources: PolicyResources, extract_pages: ExtractPages) -> StartupCheck:
    def run(context: StartupContext) -> str:
        path = context.settings.policies_pdf_path
        failure: StartupError | None = None
        try:
            manual = parse_policy_manual(extract_pages(path), source_name=path.name)
        except PolicyManualError as error:
            failure = StartupError(error.message)
        # Raised outside the `except`: one pattern for every startup failure of the F03.
        if failure is not None:
            raise failure
        resources.manual = manual
        count = len(manual.chunks)
        return f"{MANUAL_CHECK_NAME}: {count} trechos e {TABLES_CHECKED} tabelas conferidas"

    return StartupCheck(MANUAL_CHECK_NAME, run, POLICY_MANUAL_BUDGET_SECONDS)


def _index_check(
    resources: PolicyResources, embeddings_factory: EmbeddingsFactory | None, sleep: Sleep
) -> StartupCheck:
    def run(context: StartupContext) -> str:
        manual = resources.manual
        if manual is None:
            logger.error("The policy index check ran before the manual check passed")
            raise StartupError(UNEXPECTED_ERROR_MESSAGE)
        # Imported here: the fake mode and the packages that only import `policies` never pay
        # for the providers module (it pulls LangChain).
        from sustenido_sdr import providers

        settings = context.settings
        embeddings = (embeddings_factory or providers.build_embeddings)(settings)
        started = context.timer()
        own_limit = min(POLICY_INDEX_BUDGET_SECONDS, POLICY_INDEX_MAX_SECONDS)

        def time_left() -> float:
            return min(context.remaining_seconds(), own_limit - (context.timer() - started))

        last: _Attempt | None = None
        waits = (*EMBEDDING_RETRY_WAITS_SECONDS, None)
        for wait in waits:
            timeout = min(EMBEDDING_CALL_TIMEOUT_SECONDS, time_left())
            if timeout <= 0:
                break
            last = _build_with_deadline(manual, embeddings, settings.policy_min_similarity, timeout)
            if last.index is not None or last.unexpected:
                break
            if isinstance(last.error, (EmbeddingKeyRejectedError, EmbeddingModelError)):
                break  # a wrong key or model name does not get better by trying again
            if wait is None or time_left() <= wait:
                break
            sleep(wait)
        if last is not None and last.index is not None:
            resources.index = last.index
            return f"{INDEX_CHECK_NAME}: pronto, em memória"
        raise _failure_for(last)

    return StartupCheck(INDEX_CHECK_NAME, run, POLICY_INDEX_BUDGET_SECONDS)


def _failure_for(attempt: _Attempt | None) -> StartupError:
    """The startup error for the last attempt, which did not build the index (None: no time)."""
    if attempt is not None and attempt.unexpected:
        return StartupError(UNEXPECTED_ERROR_MESSAGE)
    if attempt is not None and isinstance(attempt.error, EmbeddingKeyRejectedError):
        return StartupError(KEY_REJECTED_MESSAGE)
    if attempt is not None and isinstance(attempt.error, EmbeddingModelError):
        return StartupError(INVALID_VARIABLE_MESSAGE.format(name=EMBEDDING_MODEL_VARIABLE))
    # No time left, timeout, or EmbeddingUnavailableError after the retries.
    if attempt is None:
        reason = "no time left"
    elif attempt.timed_out:
        reason = "timed out"
    else:
        reason = type(attempt.error).__name__
    logger.debug("Policy index not built (%s)", reason)
    return StartupError(INDEX_UNAVAILABLE_MESSAGE)


def policy_startup_checks(
    resources: PolicyResources,
    *,
    extract_pages: ExtractPages = extract_pdf_pages,
    embeddings_factory: EmbeddingsFactory | None = None,
    sleep: Sleep = time.sleep,
) -> tuple[StartupCheck, StartupCheck]:
    """The two checks, tied to `resources`. The keyword arguments are the test seams: the page
    extraction, the embeddings factory (default: `providers.build_embeddings`) and the sleep
    between attempts."""
    return (
        _manual_check(resources, extract_pages),
        _index_check(resources, embeddings_factory, sleep),
    )


def register_policy_checks(
    resources: PolicyResources,
    *,
    extract_pages: ExtractPages = extract_pdf_pages,
    embeddings_factory: EmbeddingsFactory | None = None,
    sleep: Sleep = time.sleep,
) -> None:
    """Register both checks in the F01 registry, after the ones already there. Call it once per
    process: the registry refuses a repeated name (`ValueError`)."""
    manual_check, index_check = policy_startup_checks(
        resources,
        extract_pages=extract_pages,
        embeddings_factory=embeddings_factory,
        sleep=sleep,
    )
    register_check(manual_check)
    register_check(index_check)
