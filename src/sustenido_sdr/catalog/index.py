"""In-memory vector index of the products and its search (F06 spec §3, §5, §6; Regras 1 e 14).

The index lives only in RAM (`InMemoryVectorStore`, nothing is dumped to disk) and answers open
questions by similarity. It returns product ids and nothing else: price, stock, availability and
promotion always come from the exact query of F02 (Regra 1), so the indexed text carries none of
them. With 65 products ranking every document is instant; with a bigger catalog the README
recommends a vector database and FAISS instead of the in-RAM index.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Iterable
from typing import TYPE_CHECKING

from sustenido_sdr.catalog.product_facts import spec_pairs
from sustenido_sdr.data.models import Product

if TYPE_CHECKING:
    from langchain_core.embeddings import Embeddings
    from langchain_core.vectorstores import InMemoryVectorStore

logger = logging.getLogger(__name__)

PRODUCT_INDEX_ERROR_MESSAGE = "The product embeddings provider failed"
_DOCUMENT_ID_PREFIX = "product-"
_PRODUCT_ID_KEY = "product_id"


class ProductIndexError(Exception):
    """The embeddings provider failed. The message is fixed text: never the provider's own, which
    can echo the response body or the key (Regra 14). Neither a cause nor a context is kept."""

    def __init__(self) -> None:
        super().__init__(PRODUCT_INDEX_ERROR_MESSAGE)


def _typed_failure(error: Exception) -> ProductIndexError:
    """Log the error type only and return the typed failure, to be raised outside the `except`."""
    logger.warning("Product embeddings failed: %s", type(error).__name__)
    return ProductIndexError()


def _indexed_text(product: Product) -> str:
    """Name, category, description and the specs in Portuguese: never price, stock, availability
    or promotion (Regra 1)."""
    parts = [f"{product.name}."]
    if product.category_name is not None:
        parts.append(f"Categoria: {product.category_name}.")
    description = product.description.strip()
    if description:
        parts.append(description)
    pairs = spec_pairs(product.specs)
    if pairs:
        parts.append("Especificações: " + "; ".join(f"{label}: {value}" for label, value in pairs))
    return " ".join(parts)


class ProductIndex:
    """The vector index of the products. Build it with `build_product_index`."""

    def __init__(self, store: InMemoryVectorStore, size: int) -> None:
        self._store = store
        self._size = size

    def __len__(self) -> int:
        return self._size

    def ranked_ids(self, query: str) -> tuple[int, ...]:
        """Every product id by similarity to the query (highest first), ties by the lower id.

        A blank query returns `()` without calling the embeddings. A provider failure raises
        `ProductIndexError`; the caller owns the timeout and the retries (F05). The caller keeps
        only the ids that pass the exact filters of F02.
        """
        if not query.strip():
            return ()
        started = time.monotonic()
        failure: ProductIndexError | None = None
        vector: list[float] = []
        try:
            vector = self._store.embeddings.embed_query(query)
        except Exception as error:  # noqa: BLE001 - third-party boundary: fail typed, no detail
            failure = _typed_failure(error)
        if failure is not None:
            raise failure
        scored = self._store.similarity_search_with_score_by_vector(vector, k=len(self))
        ranked = sorted(scored, key=lambda item: (-item[1], item[0].metadata[_PRODUCT_ID_KEY]))
        ids = tuple(document.metadata[_PRODUCT_ID_KEY] for document, _ in ranked)
        # Counts and time only: the query can hold personal data (Regra 10).
        logger.debug(
            "Product search: %d product(s) ranked, %.3f s", len(ids), time.monotonic() - started
        )
        return ids


def build_product_index(products: Iterable[Product], embeddings: Embeddings) -> ProductIndex:
    """Embed every product in one batch call and keep the vectors in memory.

    Raises `ProductIndexError` when the provider fails. Writes nothing to disk.
    """
    # Imported here: the vector store is only needed when an index is built (startup budget).
    from langchain_core.documents import Document
    from langchain_core.vectorstores import InMemoryVectorStore

    documents = [
        Document(
            id=f"{_DOCUMENT_ID_PREFIX}{product.product_id}",
            page_content=_indexed_text(product),
            metadata={_PRODUCT_ID_KEY: product.product_id},
        )
        for product in products
    ]
    store = InMemoryVectorStore(embeddings)
    started = time.monotonic()
    failure: ProductIndexError | None = None
    try:
        store.add_documents(documents)
    except Exception as error:  # noqa: BLE001 - third-party boundary: fail typed, no detail
        failure = _typed_failure(error)
    if failure is not None:
        raise failure
    logger.debug(
        "Product index built: %d products, %.3f s", len(documents), time.monotonic() - started
    )
    return ProductIndex(store, len(documents))
