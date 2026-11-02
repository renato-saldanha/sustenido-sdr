"""In-memory vector index of the policy chunks and its search (F03 spec §3, §5, §6).

The index lives only in RAM (`InMemoryVectorStore`, nothing is dumped to disk). With 25 chunks the
exhaustive search is instant; with a bigger manual the README recommends a vector database with
the data indexed, and FAISS instead of the in-RAM index, for high volumes.

`search` never returns the "least bad" chunk: with nothing at or above the threshold the list is
empty, and the caller (F08) says it does not have the information.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

from sustenido_sdr.policies.manual import PolicyChunk, PolicyManual

if TYPE_CHECKING:
    from langchain_core.embeddings import Embeddings
    from langchain_core.vectorstores import InMemoryVectorStore

logger = logging.getLogger(__name__)

POLICY_TOP_K = 4
_DOCUMENT_ID_PREFIX = "policy-"
_KEY_REJECTED_STATUSES = frozenset({401, 403})
_BAD_REQUEST_STATUS = 400
_MODEL_NOT_FOUND_STATUS = 404
_KEY_REASON_PREFIX = "API_KEY"
# How far down the `__cause__` chain to look for the SDK error that carries the HTTP status.
_MAX_CAUSE_DEPTH = 4


class EmbeddingError(Exception):
    """The embeddings provider failed. Messages are fixed text: never the provider's own text,
    which can echo the response body (Regra 14). Neither a cause nor a context is kept."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class EmbeddingUnavailableError(EmbeddingError):
    """No network, timeout, HTTP 429 or 5xx: worth trying again."""


class EmbeddingKeyRejectedError(EmbeddingError):
    """The provider refused the key (HTTP 401, 403, or 400 with an API_KEY reason)."""


class EmbeddingModelError(EmbeddingError):
    """The provider rejected the embedding model name (HTTP 404, or 400 without a key reason)."""


@dataclass(frozen=True)
class PolicyPassage:
    """A chunk returned by a search: the body, where it is in the manual and how similar it is."""

    section: str
    title: str
    page: int
    text: str
    score: float


def _causes(error: BaseException) -> list[BaseException]:
    chain: list[BaseException] = []
    current: BaseException | None = error
    while current is not None and len(chain) < _MAX_CAUSE_DEPTH:
        chain.append(current)
        current = current.__cause__
    return chain


def _status_of(error: BaseException) -> int | None:
    """The HTTP status of the SDK error behind `error` (structured data, never its text)."""
    for candidate in _causes(error):
        status = getattr(candidate, "code", None)
        if isinstance(status, int) and not isinstance(status, bool):
            return status
    return None


def _reasons_of(error: BaseException) -> set[str]:
    """The ErrorInfo `reason` codes of a Gemini error (the same reading as `providers`)."""
    reasons: set[str] = set()
    for candidate in _causes(error):
        details = getattr(candidate, "details", None)
        inner = details.get("error", details) if isinstance(details, dict) else None
        items = inner.get("details") if isinstance(inner, dict) else None
        for item in items or []:
            if isinstance(item, dict) and isinstance(item.get("reason"), str):
                reasons.add(item["reason"])
    return reasons


def _classify(error: BaseException) -> EmbeddingError:
    """Map a provider failure to a typed error by HTTP status and reason code, never by text."""
    status = _status_of(error)
    logger.warning(
        "Policy embeddings failed: %s (status %s)", type(error).__name__, status or "none"
    )
    if status in _KEY_REJECTED_STATUSES:
        return EmbeddingKeyRejectedError(
            f"Embeddings provider refused the key (HTTP {status})", status
        )
    if status == _BAD_REQUEST_STATUS:
        # Gemini answers 400 both for a bad key (reason API_KEY_INVALID) and for a bad argument,
        # such as a malformed model name.
        if any(reason.startswith(_KEY_REASON_PREFIX) for reason in _reasons_of(error)):
            return EmbeddingKeyRejectedError(
                "Embeddings provider refused the key (HTTP 400)", status
            )
        return EmbeddingModelError("Embeddings model name rejected (HTTP 400)", status)
    if status == _MODEL_NOT_FOUND_STATUS:
        return EmbeddingModelError("Embeddings model not found (HTTP 404)", status)
    if status is not None:
        return EmbeddingUnavailableError(f"Embeddings provider unavailable (HTTP {status})", status)
    return EmbeddingUnavailableError("Embeddings provider unreachable or timed out")


class PolicyIndex:
    """The vector index of the manual chunks. Build it with `build_policy_index`."""

    def __init__(
        self,
        store: InMemoryVectorStore,
        chunks: tuple[PolicyChunk, ...],
        min_similarity: float,
    ) -> None:
        self._store = store
        self._chunks = {f"{_DOCUMENT_ID_PREFIX}{chunk.section}": chunk for chunk in chunks}
        self._order = {doc_id: position for position, doc_id in enumerate(self._chunks)}
        self.min_similarity = min_similarity

    def __len__(self) -> int:
        return len(self._chunks)

    def search(
        self, query: str, *, k: int = POLICY_TOP_K, min_similarity: float | None = None
    ) -> list[PolicyPassage]:
        """Up to `k` chunks with similarity at or above the threshold, best first.

        Ties follow the order of the manual. A blank query returns `[]` without calling the
        embeddings. `k` must be 1 to 4 (`ValueError`). A provider failure raises an
        `EmbeddingError` subclass; the caller owns the timeout and the retries (F05).
        """
        if not 1 <= k <= POLICY_TOP_K:
            raise ValueError(f"k must be between 1 and {POLICY_TOP_K}")
        threshold = self.min_similarity if min_similarity is None else min_similarity
        if not query.strip():
            return []
        started = time.monotonic()
        failure: EmbeddingError | None = None
        vector: list[float] = []
        try:
            vector = self._store.embeddings.embed_query(query)
        except Exception as error:  # noqa: BLE001 - third-party boundary: fail typed, no detail
            failure = _classify(error)
        if failure is not None:
            raise failure
        scored = self._store.similarity_search_with_score_by_vector(vector, k=len(self._chunks))
        ranked = sorted(
            ((document.id or "", score) for document, score in scored if score >= threshold),
            key=lambda item: (-item[1], self._order[item[0]]),
        )
        passages = [
            PolicyPassage(
                section=chunk.section,
                title=chunk.title,
                page=chunk.page,
                text=chunk.text,
                score=score,
            )
            for doc_id, score in ranked[:k]
            for chunk in (self._chunks[doc_id],)
        ]
        # Counts, scores and time only: the query can hold personal data (Regra 10).
        logger.debug(
            "Policy search: %d passage(s) at or above %.2f, best %s, %.3f s",
            len(passages),
            threshold,
            f"{passages[0].score:.3f}" if passages else "none",
            time.monotonic() - started,
        )
        return passages


def build_policy_index(
    manual: PolicyManual, embeddings: Embeddings, *, min_similarity: float
) -> PolicyIndex:
    """Embed the 25 chunks in one batch call and keep the vectors in memory.

    Raises an `EmbeddingError` subclass when the provider fails. Writes nothing to disk.
    """
    # Imported here: the vector store is only needed when an index is built (startup budget).
    from langchain_core.documents import Document
    from langchain_core.vectorstores import InMemoryVectorStore

    documents = [
        Document(
            id=f"{_DOCUMENT_ID_PREFIX}{chunk.section}",
            page_content=chunk.embedding_text,
            metadata={"section": chunk.section, "title": chunk.title, "page": chunk.page},
        )
        for chunk in manual.chunks
    ]
    store = InMemoryVectorStore(embeddings)
    started = time.monotonic()
    failure: EmbeddingError | None = None
    try:
        store.add_documents(documents)
    except Exception as error:  # noqa: BLE001 - third-party boundary: fail typed, no detail
        failure = _classify(error)
    if failure is not None:
        raise failure
    logger.debug(
        "Policy index built: %d chunks, %.3f s", len(documents), time.monotonic() - started
    )
    return PolicyIndex(store, manual.chunks, min_similarity)
