"""File cache of document embeddings, on only when `EMBEDDINGS_CACHE_FILE` is set (DEVLOG §1.62).

Every start embeds the 25 manual sections and the 65 products. The live demo opens one chat
process per visitor, and with a free-tier key a second start in the same minute exceeds the
embeddings quota (README, limitation 2). With the cache on, the vectors of those documents are kept
in a JSON file keyed by the embedding model and by a SHA-256 of each text, so a later start reads
them instead of calling the provider. The vector index itself is still built in RAM; keeping the
vectors on disk is the owner's deviation from PRD §6 F03, limited to this opt-in setting.

What the file holds: the format version, the model name and, per document, the hash and the
vector. No document text, no key and no customer data (the documents are the manual and the
catalog). Queries are never cached: each customer question goes to the provider as it comes.

The cache is an optimisation, never a reason to fail: an unreadable or foreign file counts as
empty, and a file that cannot be written leaves the vectors in memory, with a warning in the log.
Several chat processes may write at once; each write replaces the whole file atomically, so the
worst case is a process embedding again what another one already stored.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path

from langchain_core.embeddings import Embeddings

logger = logging.getLogger(__name__)

CACHE_FORMAT_VERSION = 1

Vectors = dict[str, list[float]]


def _text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _is_vector(value: object) -> bool:
    return isinstance(value, list) and all(
        isinstance(item, (int, float)) and not isinstance(item, bool) for item in value
    )


def _valid_vectors(raw: object, model: str) -> Vectors | None:
    """The vectors of a file written by this version for this model, or None."""
    if not isinstance(raw, dict):
        return None
    if raw.get("version") != CACHE_FORMAT_VERSION or raw.get("model") != model:
        return None
    vectors = raw.get("vectors")
    if not isinstance(vectors, dict) or not all(_is_vector(v) for v in vectors.values()):
        return None
    return vectors


class CachedEmbeddings(Embeddings):
    """Embeddings whose document vectors are read from, and added to, a JSON file."""

    def __init__(self, inner: Embeddings, path: Path, *, model: str) -> None:
        self._inner = inner
        self._path = path
        self._model = model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        keys = [_text_key(text) for text in texts]
        vectors = self._load()
        missing = {key: text for key, text in zip(keys, texts, strict=True) if key not in vectors}
        if missing:
            # A provider error goes up unchanged: the index checks classify it (F03, F06).
            computed = self._inner.embed_documents(list(missing.values()))
            vectors.update(zip(missing, computed, strict=True))
            self._save(vectors)
        return [vectors[key] for key in keys]

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(text)

    def _load(self) -> Vectors:
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as error:
            logger.warning("Embeddings cache unreadable, ignored: %s", type(error).__name__)
            return {}
        vectors = _valid_vectors(raw, self._model)
        if vectors is None:
            logger.warning("Embeddings cache of another format or model, ignored")
            return {}
        return vectors

    def _save(self, vectors: Vectors) -> None:
        payload = {"version": CACHE_FORMAT_VERSION, "model": self._model, "vectors": vectors}
        temp: Path | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            handle, name = tempfile.mkstemp(
                dir=self._path.parent, prefix=f".{self._path.name}.", suffix=".tmp"
            )
            temp = Path(name)
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                json.dump(payload, stream)
            os.replace(temp, self._path)
            temp = None
        except (OSError, TypeError, ValueError) as error:
            logger.warning("Embeddings cache not written: %s", type(error).__name__)
        finally:
            if temp is not None:
                with contextlib.suppress(OSError):
                    temp.unlink(missing_ok=True)
