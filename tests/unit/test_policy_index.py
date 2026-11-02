"""In-memory index of the policy chunks and its search (SVC-INDEX-01, 04; SVC-RETRIEVE-01 to 04)."""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from langchain_core.embeddings import Embeddings

from sustenido_sdr.config import load_settings
from sustenido_sdr.policies import PolicyManual, load_policy_manual
from sustenido_sdr.policies.index import (
    EmbeddingKeyRejectedError,
    EmbeddingModelError,
    EmbeddingUnavailableError,
    PolicyIndex,
    build_policy_index,
)
from sustenido_sdr.providers import build_embeddings
from tests.conftest import DATA_DIR, SENTINEL_KEY, leaks_secret

PDF_PATH = DATA_DIR / "políticas_da_loja.pdf"
CHUNK_COUNT = 25
VOCABULARY = (
    "devolução",
    "troca",
    "defeito",
    "garantia",
    "pix",
    "pagamento",
    "frete",
    "horário",
    "prazo",
    "dias",
    "whatsapp",
    "promoç",
)


class KeywordEmbeddings(Embeddings):
    """Local, deterministic double: a vector marks which vocabulary words a text contains.

    The last dimension is constant, so no vector is ever null. It records what it receives.
    """

    def __init__(self) -> None:
        self.document_calls: list[list[str]] = []
        self.queries: list[str] = []

    @staticmethod
    def _vector(text: str) -> list[float]:
        lowered = text.lower()
        return [1.0 if word in lowered else 0.0 for word in VOCABULARY] + [0.1]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls.append(list(texts))
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._vector(text)


class ConstantEmbeddings(KeywordEmbeddings):
    """Every text gets the same vector: all similarities tie."""

    @staticmethod
    def _vector(text: str) -> list[float]:
        return [1.0, 0.0]


class FailingQueryEmbeddings(KeywordEmbeddings):
    """Embeds documents fine and fails every query with `error`."""

    def __init__(self, error: Exception) -> None:
        super().__init__()
        self._error = error

    def embed_query(self, text: str) -> list[float]:
        raise self._error


class FakeApiError(Exception):
    """Stands for the SDK's API error: it carries the HTTP status and structured details."""

    def __init__(self, code: int | None = None, reason: str | None = None) -> None:
        super().__init__(f"response body echoing {SENTINEL_KEY}")
        self.code = code
        self.details = {"error": {"details": [{"reason": reason}]}} if reason else None


@pytest.fixture(scope="module")
def manual() -> PolicyManual:
    return load_policy_manual(PDF_PATH)


def _index(manual: PolicyManual, embeddings: Embeddings, threshold: float = 0.0) -> PolicyIndex:
    return build_policy_index(manual, embeddings, min_similarity=threshold)


def _snapshot(*roots: Path) -> dict[str, tuple[int, int]]:
    found = {}
    for root in roots:
        if root.exists():
            for path in root.rglob("*"):
                stat = path.stat()
                found[str(path)] = (stat.st_size, stat.st_mtime_ns)
    return found


def test_index_holds_all_chunks_in_memory(
    manual: PolicyManual, data_copy: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from langchain_core.vectorstores import InMemoryVectorStore

    def refuse_dump(self: object, path: str) -> None:
        raise AssertionError("the index must never be dumped to disk")

    monkeypatch.setattr(InMemoryVectorStore, "dump", refuse_dump)
    embeddings = KeywordEmbeddings()
    watched = (tmp_path, data_copy, Path(".history"))
    before = _snapshot(*watched)
    index = _index(manual, embeddings)
    assert len(index) == CHUNK_COUNT
    assert len(embeddings.document_calls) == 1
    assert len(embeddings.document_calls[0]) == CHUNK_COUNT
    assert embeddings.document_calls[0] == [chunk.embedding_text for chunk in manual.chunks]
    assert _snapshot(*watched) == before


def test_index_with_fake_mode_embeddings_builds_within_thirty_seconds(
    manual: PolicyManual, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    embeddings = build_embeddings(load_settings(env_file=None))
    started = time.monotonic()
    index = _index(manual, embeddings)
    assert time.monotonic() - started < 30
    assert len(index) == CHUNK_COUNT
    assert index.search("aceitam pix?", min_similarity=0.0)


def test_search_orders_by_score_and_caps_at_four(manual: PolicyManual) -> None:
    index = _index(manual, KeywordEmbeddings())
    passages = index.search("prazo de devolução, troca por defeito e garantia")
    assert 1 <= len(passages) <= 4
    scores = [passage.score for passage in passages]
    assert scores == sorted(scores, reverse=True)
    assert len(passages) == 4
    for passage in passages:
        chunk = manual.chunk(passage.section)
        assert (passage.title, passage.page, passage.text) == (chunk.title, chunk.page, chunk.text)
        assert 0.0 <= passage.score <= 1.0 + 1e-9


def test_search_finds_the_matching_section(manual: PolicyManual) -> None:
    index = _index(manual, KeywordEmbeddings())
    passages = index.search("pix pagamento")
    payment = next(p for p in passages[:2] if p.section == "3")
    assert "5% de desconto sobre o preço de tabela" in payment.text


def test_ties_follow_manual_order(manual: PolicyManual) -> None:
    index = _index(manual, ConstantEmbeddings())
    passages = index.search("qualquer coisa", k=4)
    assert [passage.section for passage in passages] == ["1", "1.1", "1.2", "2"]
    assert {round(passage.score, 6) for passage in passages} == {1.0}
    assert [p.section for p in index.search("qualquer coisa", k=1)] == ["1"]


def test_nothing_above_threshold_returns_empty_list(manual: PolicyManual) -> None:
    index = _index(manual, KeywordEmbeddings())
    query = "previsão do tempo amanhã"
    best = index.search(query, min_similarity=0.0)
    assert best, "control: with threshold 0 the query still finds something"
    assert index.search(query, min_similarity=best[0].score + 0.001) == []
    assert index.search("aceitam pix?", min_similarity=1.5) == []


def test_threshold_is_inclusive(manual: PolicyManual) -> None:
    index = _index(manual, KeywordEmbeddings())
    exact = index.search("aceitam pix?", min_similarity=0.0)[0].score
    kept = index.search("aceitam pix?", min_similarity=exact)
    assert kept
    assert kept[0].score == exact


def test_blank_query_skips_embeddings(manual: PolicyManual) -> None:
    embeddings = KeywordEmbeddings()
    index = _index(manual, embeddings)
    assert index.search("") == []
    assert index.search("   ") == []
    assert index.search("\n\t") == []
    assert embeddings.queries == []


@pytest.mark.parametrize("k", [0, 5, -1])
def test_k_outside_one_to_four_is_refused(manual: PolicyManual, k: int) -> None:
    embeddings = KeywordEmbeddings()
    index = _index(manual, embeddings)
    with pytest.raises(ValueError, match="k must be"):
        index.search("garantia", k=k)
    assert embeddings.queries == []


def test_default_threshold_comes_from_the_index(manual: PolicyManual) -> None:
    low = _index(manual, KeywordEmbeddings(), threshold=0.0)
    strict = _index(manual, KeywordEmbeddings(), threshold=0.5)
    query = "prazo de devolução, troca por defeito e garantia"
    assert strict.min_similarity == 0.5
    assert strict.search(query) == strict.search(query, min_similarity=0.5)
    assert strict.search(query) == [p for p in low.search(query) if p.score >= 0.5]
    assert len(strict.search(query)) < len(low.search(query))


def test_search_logs_counts_not_the_query(
    manual: PolicyManual, caplog: pytest.LogCaptureFixture
) -> None:
    index = _index(manual, KeywordEmbeddings())
    with caplog.at_level(logging.DEBUG):
        index.search("meu telefone é (67) 99999-0123")
    assert caplog.records
    assert "99999" not in caplog.text


# --- Typed provider errors (no third-party text, no cause, no context). ---


def _assert_clean(error: BaseException) -> None:
    assert error.__cause__ is None
    assert error.__context__ is None
    assert not leaks_secret(SENTINEL_KEY, str(error), repr(error))


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (FakeApiError(401), EmbeddingKeyRejectedError),
        (FakeApiError(403), EmbeddingKeyRejectedError),
        (FakeApiError(400, "API_KEY_INVALID"), EmbeddingKeyRejectedError),
        (FakeApiError(400, "INVALID_ARGUMENT"), EmbeddingModelError),
        (FakeApiError(400), EmbeddingModelError),
        (FakeApiError(404), EmbeddingModelError),
        (FakeApiError(429), EmbeddingUnavailableError),
        (FakeApiError(503), EmbeddingUnavailableError),
        (FakeApiError(None), EmbeddingUnavailableError),
        (TimeoutError("took too long"), EmbeddingUnavailableError),
    ],
)
def test_search_failures_are_typed(
    manual: PolicyManual, error: Exception, expected: type[Exception]
) -> None:
    wrapped = RuntimeError(f"Error embedding content: {error}")
    wrapped.__cause__ = error  # the LangChain integration raises `... from e`
    index = _index(manual, FailingQueryEmbeddings(wrapped))
    with pytest.raises(expected) as info:
        index.search("aceitam pix?")
    _assert_clean(info.value)


def test_failure_log_has_only_type_and_status(
    manual: PolicyManual, caplog: pytest.LogCaptureFixture
) -> None:
    wrapped = RuntimeError(f"echo {SENTINEL_KEY}")
    wrapped.__cause__ = FakeApiError(401)
    index = _index(manual, FailingQueryEmbeddings(wrapped))
    with caplog.at_level(logging.DEBUG), pytest.raises(EmbeddingKeyRejectedError):
        index.search("aceitam pix?")
    assert "401" in caplog.text
    assert "RuntimeError" in caplog.text
    assert not leaks_secret(SENTINEL_KEY, caplog.text)


def test_build_failure_is_typed(manual: PolicyManual) -> None:
    class FailingDocuments(KeywordEmbeddings):
        def embed_documents(self, texts: list[str]) -> list[list[float]]:
            raise FakeApiError(503)

    with pytest.raises(EmbeddingUnavailableError) as info:
        _index(manual, FailingDocuments())
    _assert_clean(info.value)


# --- Real Gemini embeddings class against a local stand-in for the endpoint. ---


class _EmbeddingsStub(BaseHTTPRequestHandler):
    def do_POST(self) -> None:  # noqa: N802 - http.server naming
        server = self.server
        server.requests += 1  # type: ignore[attr-defined]
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        error = {
            "code": server.status,  # type: ignore[attr-defined]
            "message": f"leaked {SENTINEL_KEY}",
            "status": "STUB",
            "details": [{"reason": server.reason}] if server.reason else [],  # type: ignore[attr-defined]
        }
        body = json.dumps({"error": error}).encode()
        self.send_response(server.status)  # type: ignore[attr-defined]
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


@pytest.fixture
def embeddings_stub() -> Iterator[ThreadingHTTPServer]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _EmbeddingsStub)
    server.status = 200  # type: ignore[attr-defined]
    server.reason = None  # type: ignore[attr-defined]
    server.requests = 0  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def _gemini_embeddings(base_url: str | None = None) -> Embeddings:
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001", google_api_key=SENTINEL_KEY, base_url=base_url
    )


@pytest.mark.parametrize(
    ("status", "reason", "expected"),
    [
        (401, None, EmbeddingKeyRejectedError),
        (403, None, EmbeddingKeyRejectedError),
        (400, "API_KEY_INVALID", EmbeddingKeyRejectedError),
        (400, "INVALID_ARGUMENT", EmbeddingModelError),
        (404, None, EmbeddingModelError),
        (429, None, EmbeddingUnavailableError),
        (503, None, EmbeddingUnavailableError),
    ],
)
def test_provider_errors_are_typed_without_cause(
    manual: PolicyManual,
    embeddings_stub: ThreadingHTTPServer,
    caplog: pytest.LogCaptureFixture,
    status: int,
    reason: str | None,
    expected: type[Exception],
) -> None:
    embeddings_stub.status = status  # type: ignore[attr-defined]
    embeddings_stub.reason = reason  # type: ignore[attr-defined]
    host, port = embeddings_stub.server_address[:2]
    embeddings = _gemini_embeddings(f"http://{host}:{port}")
    with caplog.at_level(logging.DEBUG), pytest.raises(expected) as info:
        _index(manual, embeddings)
    _assert_clean(info.value)
    assert not leaks_secret(SENTINEL_KEY, caplog.text)
    assert embeddings_stub.requests == 1  # type: ignore[attr-defined]


def test_blocked_network_is_unavailable(
    manual: PolicyManual,
    network_attempts: list[tuple[object, ...]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.DEBUG), pytest.raises(EmbeddingUnavailableError) as info:
        _index(manual, _gemini_embeddings())
    assert network_attempts
    _assert_clean(info.value)
    assert not leaks_secret(SENTINEL_KEY, caplog.text)
