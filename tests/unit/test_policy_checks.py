"""Startup checks of the policies: registration, order, lines and failures (SVC-STARTUP-*)."""

from __future__ import annotations

import logging
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from langchain_core.embeddings import Embeddings

from sustenido_sdr import startup
from sustenido_sdr.config import Settings, load_settings
from sustenido_sdr.policies import PolicyResources, register_policy_checks
from sustenido_sdr.policies.checks import (
    EMBEDDING_CALL_TIMEOUT_SECONDS,
    EMBEDDING_RETRY_WAITS_SECONDS,
    POLICY_INDEX_BUDGET_SECONDS,
    POLICY_INDEX_MAX_SECONDS,
    POLICY_MANUAL_BUDGET_SECONDS,
    policy_startup_checks,
)
from sustenido_sdr.startup import StartupContext, StartupError, run_startup_checks
from tests.conftest import SENTINEL_KEY, leaks_secret, stub_base_url

# Oracle: lines and messages copied from the F03 spec (§5) and the contract.
F01_LINES = [
    "Modo dos provedores: fake",
    "Chave do Gemini: não exigida no modo fake",
    "Rastreamento (Langfuse): desligado",
    "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
]
MANUAL_LINE = "Manual de políticas: 25 trechos e 4 tabelas conferidas"
INDEX_LINE = "Índice de políticas: pronto, em memória"
DONE = "Inicialização concluída."
INDEX_UNAVAILABLE = (
    "Não consegui montar o índice de políticas agora "
    "(sem conexão ou tempo esgotado). Tente de novo."
)
KEY_REJECTED = "A chave do Gemini foi recusada. Confira o valor no .env."
BAD_EMBEDDING_MODEL = "Configuração inválida em GEMINI_EMBEDDING_MODEL. Veja .env.example."
SATURDAY_DIVERGENCE = (
    "O manual de políticas diverge do esperado em horário de funcionamento: Sábado. "
    "Confira o arquivo políticas_da_loja.pdf."
)
F01_CHECK_COUNT = 6


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with the F01 checks only, whatever ran before it."""
    monkeypatch.setattr(startup, "_REGISTRY", list(startup._REGISTRY[:F01_CHECK_COUNT]))


def _settings(data_dir: Path, **overrides: object) -> Settings:
    options: dict[str, object] = {
        "llm_mode": "fake",
        "reference_date": "2026-10-31",
        "data_dir": data_dir,
        **overrides,
    }
    return load_settings(env_file=None, **options)


def _gemini_settings(data_dir: Path) -> Settings:
    return _settings(data_dir, llm_mode="gemini", google_api_key=SENTINEL_KEY)


def _accept_key(settings: Settings, timeout: float) -> None:
    return None


def _run(settings: Settings) -> list[str]:
    return run_startup_checks(settings, key_validator=_accept_key)


def _replace_in_pages(
    pages: Sequence[str], page_no: int, old: str, new: str
) -> Callable[[Path], tuple[str, ...]]:
    assert old in pages[page_no - 1]
    changed = list(pages)
    changed[page_no - 1] = changed[page_no - 1].replace(old, new, 1)
    return lambda path: tuple(changed)


class CountingEmbeddings(Embeddings):
    """Wraps embeddings and counts the batch calls (one per build attempt)."""

    def __init__(self, inner: Embeddings) -> None:
        self._inner = inner
        self.document_calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls += 1
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._inner.embed_query(text)


def _gemini_embeddings(base_url: str | None) -> Embeddings:
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    return GoogleGenerativeAIEmbeddings(
        model="gemini-embedding-001", google_api_key=SENTINEL_KEY, base_url=base_url
    )


def test_importing_package_registers_nothing_and_stays_light(tmp_path: Path) -> None:
    script = (
        "import sys\n"
        "import sustenido_sdr.policies\n"
        "from sustenido_sdr import startup\n"
        "print(len(startup.registered_checks()))\n"
        "print('pypdf' in sys.modules)\n"
        "print('langchain_core.vectorstores' in sys.modules)\n"
        "print('sustenido_sdr.providers' in sys.modules)\n"
    )
    # UTF-8 mode: on Windows the child's output would be in the ANSI code page, and one accented
    # character (a localized OS error message) would break the UTF-8 read (DEVLOG.md §1.71).
    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=tmp_path,
        env={**os.environ, "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    assert completed.stdout.split() == ["6", "False", "False", "False"]


@pytest.mark.timing
def test_policy_checks_run_after_f01_checks(data_copy: Path) -> None:
    register_policy_checks(PolicyResources())
    started = time.monotonic()
    lines = _run(_settings(data_copy))
    assert lines == [*F01_LINES, MANUAL_LINE, INDEX_LINE, DONE]
    assert time.monotonic() - started < POLICY_INDEX_MAX_SECONDS


def test_resources_hold_manual_and_index(data_copy: Path) -> None:
    resources = PolicyResources()
    assert (resources.manual, resources.index) == (None, None)
    register_policy_checks(resources)
    _run(_settings(data_copy))
    assert resources.manual is not None
    assert len(resources.manual.chunks) == 25
    assert resources.index is not None
    assert len(resources.index) == 25
    assert resources.index.search("aceitam pix?", min_similarity=0.0)


def test_index_uses_the_configured_threshold(data_copy: Path) -> None:
    resources = PolicyResources()
    register_policy_checks(resources)
    _run(_settings(data_copy, policy_min_similarity=0.42))
    assert resources.index is not None
    assert resources.index.min_similarity == 0.42


def test_divergent_hours_stop_startup(data_copy: Path, policy_pages: tuple[str, ...]) -> None:
    resources = PolicyResources()
    register_policy_checks(
        resources,
        extract_pages=_replace_in_pages(
            policy_pages, 2, "Sábado 09:00 às 13:00", "Sábado 09:00 às 12:00"
        ),
    )
    lines: list[str] = []
    with pytest.raises(StartupError) as info:
        run_startup_checks(_settings(data_copy), key_validator=_accept_key, on_result=lines.append)
    assert info.value.message == SATURDAY_DIVERGENCE
    assert lines == F01_LINES
    assert (resources.manual, resources.index) == (None, None)


def test_address_variants_do_not_stop_startup(
    data_copy: Path, policy_pages: tuple[str, ...]
) -> None:
    register_policy_checks(
        PolicyResources(),
        extract_pages=_replace_in_pages(
            policy_pages,
            2,
            "Rua 14 de Maio, 3200 — Centro, Campo Grande - MS, 79202-333",
            "Rua 14 de Maio, 3200 - Centro, Campo Grande - MS, CEP 79202-333",
        ),
    )
    lines = _run(_settings(data_copy))
    assert MANUAL_LINE in lines
    assert lines[-1] == DONE


def test_unreadable_pdf_message_comes_from_the_extraction(data_copy: Path) -> None:
    (data_copy / "políticas_da_loja.pdf").write_bytes(b"%PDF-1.4\n")
    register_policy_checks(PolicyResources())
    with pytest.raises(StartupError) as info:
        _run(_settings(data_copy))
    assert info.value.message == (
        "Arquivo de dados não encontrado ou ilegível: políticas_da_loja.pdf. "
        "Confira se o arquivo está na pasta de dados."
    )


def test_index_retries_then_fails_when_gemini_unreachable(
    data_copy: Path,
    network_attempts: list[tuple[object, ...]],
    caplog: pytest.LogCaptureFixture,
) -> None:
    from sustenido_sdr.providers import build_embeddings

    sleeps: list[float] = []
    built: list[CountingEmbeddings] = []

    def factory(settings: Settings) -> Embeddings:
        built.append(CountingEmbeddings(build_embeddings(settings)))
        return built[0]

    register_policy_checks(PolicyResources(), embeddings_factory=factory, sleep=sleeps.append)
    with caplog.at_level(logging.DEBUG), pytest.raises(StartupError) as info:
        _run(_gemini_settings(data_copy))
    error = info.value
    assert error.message == INDEX_UNAVAILABLE
    assert network_attempts
    assert built[0].document_calls == 3
    assert sleeps == [1.0, 2.0]
    assert error.__cause__ is None
    assert error.__context__ is None
    assert not leaks_secret(SENTINEL_KEY, error.message, caplog.text)


@pytest.mark.parametrize(
    ("status", "reason", "message"),
    [
        (401, None, KEY_REJECTED),
        (403, None, KEY_REJECTED),
        (400, "API_KEY_INVALID", KEY_REJECTED),
        (404, None, BAD_EMBEDDING_MODEL),
        (400, "INVALID_ARGUMENT", BAD_EMBEDDING_MODEL),
    ],
)
def test_index_rejected_key_and_bad_model_do_not_retry(
    data_copy: Path,
    embeddings_stub: ThreadingHTTPServer,
    caplog: pytest.LogCaptureFixture,
    status: int,
    reason: str | None,
    message: str,
) -> None:
    embeddings_stub.status = status  # type: ignore[attr-defined]
    embeddings_stub.reason = reason  # type: ignore[attr-defined]
    sleeps: list[float] = []
    register_policy_checks(
        PolicyResources(),
        embeddings_factory=lambda settings: _gemini_embeddings(stub_base_url(embeddings_stub)),
        sleep=sleeps.append,
    )
    with caplog.at_level(logging.DEBUG), pytest.raises(StartupError) as info:
        _run(_gemini_settings(data_copy))
    assert info.value.message == message
    assert embeddings_stub.requests == 1  # type: ignore[attr-defined]
    assert sleeps == []
    assert info.value.__cause__ is None
    assert info.value.__context__ is None
    assert not leaks_secret(SENTINEL_KEY, info.value.message, caplog.text)


def test_server_trouble_is_retried(data_copy: Path, embeddings_stub: ThreadingHTTPServer) -> None:
    embeddings_stub.status = 503  # type: ignore[attr-defined]
    sleeps: list[float] = []
    register_policy_checks(
        PolicyResources(),
        embeddings_factory=lambda settings: _gemini_embeddings(stub_base_url(embeddings_stub)),
        sleep=sleeps.append,
    )
    with pytest.raises(StartupError) as info:
        _run(_gemini_settings(data_copy))
    assert info.value.message == INDEX_UNAVAILABLE
    assert embeddings_stub.requests == 3  # type: ignore[attr-defined]
    assert sleeps == list(EMBEDDING_RETRY_WAITS_SECONDS)


@pytest.fixture
def silent_server() -> Iterator[str]:
    """Accepts connections and never answers: the worst case of a hung Gemini."""
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(8)
    accepted: list[socket.socket] = []

    def accept_and_stay_silent() -> None:
        while True:
            try:
                accepted.append(listener.accept()[0])
            except OSError:
                return

    threading.Thread(target=accept_and_stay_silent, daemon=True).start()
    host, port = listener.getsockname()
    yield f"http://{host}:{port}"
    listener.close()
    for connection in accepted:
        connection.close()


@pytest.mark.timing
def test_index_hard_deadline(data_copy: Path, silent_server: str) -> None:
    """The build runs on a daemon thread: it is abandoned when the time left runs out."""
    sleeps: list[float] = []
    resources = PolicyResources()
    _, index_check = policy_startup_checks(
        resources,
        embeddings_factory=lambda settings: _gemini_embeddings(silent_server),
        sleep=sleeps.append,
    )
    # Seed the manual: this test exercises the index check alone, with 1.5 s left.
    from sustenido_sdr.policies import load_policy_manual

    resources.manual = load_policy_manual(data_copy / "políticas_da_loja.pdf")
    left = 1.5
    context = StartupContext(_gemini_settings(data_copy), None, deadline=time.monotonic() + left)
    started = time.monotonic()
    with pytest.raises(StartupError) as info:
        index_check.run(context)
    elapsed = time.monotonic() - started
    assert info.value.message == INDEX_UNAVAILABLE
    assert left - 0.2 <= elapsed <= left + 1.0
    assert resources.index is None
    assert sleeps == []  # no time left to wait, so no new attempt either


def test_registering_twice_is_refused() -> None:
    register_policy_checks(PolicyResources())
    with pytest.raises(ValueError, match="already registered"):
        register_policy_checks(PolicyResources())


def test_budgets_follow_the_spec() -> None:
    manual_check, index_check = policy_startup_checks(PolicyResources())
    assert manual_check.budget_seconds == POLICY_MANUAL_BUDGET_SECONDS == 3.0
    assert index_check.budget_seconds == POLICY_INDEX_BUDGET_SECONDS == 20.0
    assert POLICY_INDEX_BUDGET_SECONDS <= POLICY_INDEX_MAX_SECONDS == 30.0
    assert EMBEDDING_CALL_TIMEOUT_SECONDS == 15.0
    assert EMBEDDING_RETRY_WAITS_SECONDS == (1.0, 2.0)
    assert [manual_check.name, index_check.name] == ["Manual de políticas", "Índice de políticas"]
