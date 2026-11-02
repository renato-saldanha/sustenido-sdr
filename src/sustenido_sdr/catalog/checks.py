"""Start-up check "Índice de produtos": build the product index once, in memory (F06 spec §3, §5).

Same pattern as the F03 index check, with a budget of 2 s: data 5 s, policies 23 s and products
2 s are the 30 s that `.claude/rules/limites-criticos.md` gives to data and indexes. Registering
is explicit (`register_catalog_checks`, called by the `check` command and later by the F12
`lifespan` and the F13 start-up), and importing this module does nothing and stays light (no
pandas, no vector store): the `check` command imports it before any check runs.

The result goes into a `CatalogResources` passed in by the caller, so the F12 `lifespan` keeps what
the check built.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sustenido_sdr.config import Settings
from sustenido_sdr.startup import (
    UNEXPECTED_ERROR_MESSAGE,
    StartupCheck,
    StartupContext,
    StartupError,
    register_check,
)

if TYPE_CHECKING:
    from langchain_core.embeddings import Embeddings

    from sustenido_sdr.catalog.index import ProductIndex, ProductIndexError
    from sustenido_sdr.data.models import Product

logger = logging.getLogger(__name__)

PRODUCT_INDEX_CHECK_NAME = "Índice de produtos"
PRODUCT_INDEX_BUDGET_SECONDS = 2.0
PRODUCT_INDEX_UNAVAILABLE_MESSAGE = (
    "Não consegui montar o índice de produtos agora (sem conexão ou tempo esgotado). Tente de novo."
)

EmbeddingsFactory = Callable[[Settings], "Embeddings"]


@dataclass
class CatalogResources:
    """What the check built, filled in when it passes (the F12 `lifespan` reads it)."""

    index: ProductIndex | None = None


@dataclass
class _Attempt:
    """The outcome of the one build of the index: an index, a typed error or no answer in time."""

    index: ProductIndex | None = None
    error: ProductIndexError | None = None
    unexpected: bool = False
    timed_out: bool = False


def _build_with_deadline(
    products: Sequence[Product], embeddings: Embeddings, timeout: float
) -> _Attempt:
    """Build the index on a daemon thread and give up after `timeout`.

    A `ThreadPoolExecutor` would be joined at interpreter exit and hold the process; the
    LangChain Gemini integration passes no per-call timeout to the embeddings. A hung daemon
    thread does not stop the process from exiting with code 1, and it never touches the
    resources: only a build that finished in time is kept by the caller.
    """
    # Imported here: the index module brings the product facts, and with them pandas.
    from sustenido_sdr.catalog.index import ProductIndexError, build_product_index

    attempt = _Attempt()

    def work() -> None:
        try:
            attempt.index = build_product_index(products, embeddings)
        except ProductIndexError as error:
            attempt.error = error
        except Exception:
            logger.exception("Product index build raised an unexpected error")
            attempt.unexpected = True

    thread = threading.Thread(target=work, name="product-index-build", daemon=True)
    thread.start()
    thread.join(timeout)
    if thread.is_alive():
        attempt.timed_out = True
    return attempt


def _failure_for(attempt: _Attempt) -> StartupError:
    """The startup error for an attempt that did not build the index."""
    if attempt.unexpected:
        return StartupError(UNEXPECTED_ERROR_MESSAGE)
    reason = "timed out" if attempt.timed_out else type(attempt.error).__name__
    logger.debug("Product index not built (%s)", reason)
    return StartupError(PRODUCT_INDEX_UNAVAILABLE_MESSAGE)


def catalog_startup_check(
    resources: CatalogResources, *, embeddings_factory: EmbeddingsFactory | None = None
) -> StartupCheck:
    """The check, tied to `resources`. The keyword argument is the test seam: the embeddings
    factory (default: `providers.build_embeddings`)."""

    def run(context: StartupContext) -> str:
        # Imported here: the fake mode and the packages that only import `catalog.checks` never
        # pay for pandas (the store) or LangChain (the providers).
        from sustenido_sdr import providers
        from sustenido_sdr.data.store import get_data_store

        settings = context.settings
        products = get_data_store(settings).products()
        embeddings = (embeddings_factory or providers.build_embeddings)(settings)
        attempt = _build_with_deadline(products, embeddings, context.remaining_seconds())
        if attempt.index is None:
            # Raised here, outside any `except`: the provider error is not kept as cause or
            # context, and it carried no text of its own (Regra 14).
            raise _failure_for(attempt)
        resources.index = attempt.index
        return f"{PRODUCT_INDEX_CHECK_NAME}: {len(attempt.index)} produtos, em memória"

    return StartupCheck(PRODUCT_INDEX_CHECK_NAME, run, PRODUCT_INDEX_BUDGET_SECONDS)


def register_catalog_checks(
    resources: CatalogResources, *, embeddings_factory: EmbeddingsFactory | None = None
) -> None:
    """Register the check in the F01 registry, after the ones already there. Call it once per
    process: the registry refuses a repeated name (`ValueError`)."""
    register_check(catalog_startup_check(resources, embeddings_factory=embeddings_factory))
