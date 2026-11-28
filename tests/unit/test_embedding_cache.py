"""The file cache of document embeddings (`EMBEDDINGS_CACHE_FILE`, DEVLOG §1.62).

The cache only spares a start from embedding the manual and the catalog again: the vectors it
returns are the provider's own, a query is never cached, and a bad or unwritable file never
stops the start. Red zone (F01 configuration, Regras 14 and 28): the file never holds the key.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings

from sustenido_sdr.config import load_settings
from sustenido_sdr.embedding_cache import CachedEmbeddings
from sustenido_sdr.providers import build_embeddings
from tests.conftest import SENTINEL_KEY, leaks_secret, run_cli

DIMENSION = 8
MODEL = "modelo-a"
TEXTS = ["Trocas em até 7 dias", "Takamine GD20 Dreadnought", "Horário de sábado"]
# PRD §6 F02 and F03: 25 manual sections and 65 products, one document each.
MANUAL_SECTIONS = 25
PRODUCTS = 65


class CountingEmbeddings(Embeddings):
    """Deterministic vectors that record every text sent to the provider."""

    def __init__(self) -> None:
        self._inner = DeterministicFakeEmbedding(size=DIMENSION)
        self.documents: list[str] = []
        self.queries: list[str] = []

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.documents.extend(texts)
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._inner.embed_query(text)


def _oracle(texts: list[str]) -> list[list[float]]:
    return DeterministicFakeEmbedding(size=DIMENSION).embed_documents(texts)


def _cached(path: Path, inner: Embeddings, model: str = MODEL) -> CachedEmbeddings:
    return CachedEmbeddings(inner, path, model=model)


def test_the_vectors_are_the_providers_own_on_both_starts(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"

    first = _cached(path, CountingEmbeddings()).embed_documents(TEXTS)
    second = _cached(path, CountingEmbeddings()).embed_documents(TEXTS)

    assert first == _oracle(TEXTS)
    assert second == _oracle(TEXTS)


def test_a_second_start_reads_the_file_instead_of_the_provider(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    _cached(path, CountingEmbeddings()).embed_documents(TEXTS)
    again = CountingEmbeddings()

    _cached(path, again).embed_documents(TEXTS)

    assert again.documents == []


def test_only_texts_missing_from_the_file_go_to_the_provider(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    _cached(path, CountingEmbeddings()).embed_documents(TEXTS[:2])
    later = CountingEmbeddings()

    vectors = _cached(path, later).embed_documents(TEXTS)

    assert later.documents == [TEXTS[2]]
    assert vectors == _oracle(TEXTS)


def test_vectors_of_another_model_are_not_reused(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    _cached(path, CountingEmbeddings(), model="modelo-a").embed_documents(TEXTS)
    other = CountingEmbeddings()

    _cached(path, other, model="modelo-b").embed_documents(TEXTS)

    assert other.documents == TEXTS


def test_queries_always_go_to_the_provider_and_are_not_written(tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    inner = CountingEmbeddings()
    cached = _cached(path, inner)

    cached.embed_query("aceitam pix?")
    cached.embed_query("aceitam pix?")

    assert inner.queries == ["aceitam pix?", "aceitam pix?"]
    assert not path.exists()


@pytest.mark.parametrize(
    "content",
    [
        "{não é json",
        "[]",
        json.dumps({"version": 1, "model": MODEL, "vectors": {"x": "não é vetor"}}),
        json.dumps({"version": 999, "model": MODEL, "vectors": {}}),
    ],
    ids=["not-json", "not-an-object", "bad-vector", "other-version"],
)
def test_an_unreadable_file_is_ignored_and_rewritten(tmp_path: Path, content: str) -> None:
    path = tmp_path / "cache.json"
    path.write_text(content, encoding="utf-8")
    inner = CountingEmbeddings()

    vectors = _cached(path, inner).embed_documents(TEXTS)
    again = CountingEmbeddings()
    _cached(path, again).embed_documents(TEXTS)

    assert vectors == _oracle(TEXTS)
    assert inner.documents == TEXTS
    assert again.documents == []


def test_a_file_that_cannot_be_written_does_not_stop_the_start(tmp_path: Path) -> None:
    # A folder where the file should be: it can be neither read nor replaced.
    path = tmp_path / "cache.json"
    path.mkdir()

    vectors = _cached(path, CountingEmbeddings()).embed_documents(TEXTS)

    assert vectors == _oracle(TEXTS)


def test_the_file_never_holds_the_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    path = tmp_path / "cache.json"
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("GOOGLE_API_KEY", SENTINEL_KEY)
    monkeypatch.setenv("EMBEDDINGS_CACHE_FILE", str(path))

    build_embeddings(load_settings(env_file=None)).embed_documents(TEXTS)

    assert not leaks_secret(SENTINEL_KEY, path.read_text(encoding="utf-8"))


def test_build_embeddings_caches_only_when_the_file_is_set(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    plain = build_embeddings(load_settings(env_file=None))
    monkeypatch.setenv("EMBEDDINGS_CACHE_FILE", str(tmp_path / "cache.json"))

    cached = build_embeddings(load_settings(env_file=None))

    assert not isinstance(plain, CachedEmbeddings)
    assert isinstance(cached, CachedEmbeddings)


def test_check_writes_the_vectors_of_the_manual_and_the_catalog(
    tmp_path: Path, data_copy: Path
) -> None:
    path = tmp_path / "cache" / "embeddings.json"

    result = run_cli(tmp_path, "check", LLM_MODE="fake", EMBEDDINGS_CACHE_FILE=str(path))

    assert result.returncode == 0, result.stderr
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert len(stored["vectors"]) == MANUAL_SECTIONS + PRODUCTS
