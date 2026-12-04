"""Start-up check "Índice de produtos": line, container, deadline and failures
(SVC-STARTUP-01, SVC-STARTUP-02)."""

from __future__ import annotations

import dataclasses
import logging
import threading
import time
from pathlib import Path

import pytest

from sustenido_sdr.catalog.checks import (
    PRODUCT_INDEX_BUDGET_SECONDS,
    CatalogResources,
    catalog_startup_check,
    register_catalog_checks,
)
from sustenido_sdr.config import Settings, load_settings
from sustenido_sdr.data.checks import register_data_checks
from sustenido_sdr.data.models import Product
from sustenido_sdr.data.store import get_data_store
from sustenido_sdr.startup import StartupContext, StartupError, run_startup_checks
from tests.conftest import SENTINEL_KEY, leaks_secret
from tests.unit.catalog.helpers import BlockingFailingEmbeddings, FailingEmbeddings

pytestmark = pytest.mark.usefixtures("isolated_startup")

# Oracle: lines and messages copied from the F01, F02 and F06 specs (§5) and the contract.
F01_LINES = [
    "Modo dos provedores: fake",
    "Chave do Gemini: não exigida no modo fake",
    "Rastreamento (Langfuse): desligado",
    "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
    "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)",
]
DATA_LINE = (
    "Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, "
    "20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)"
)
INDEX_LINE = "Índice de produtos: 65 produtos, em memória"
DONE = "Inicialização concluída."
INDEX_UNAVAILABLE = (
    "Não consegui montar o índice de produtos agora (sem conexão ou tempo esgotado). Tente de novo."
)
UNEXPECTED_FAILURE = "Algo deu errado na inicialização. Veja o log."
STARTUP_MAX_SECONDS = 30


def _settings(data_dir: Path) -> Settings:
    return load_settings(
        env_file=None, llm_mode="fake", reference_date="2026-10-31", data_dir=data_dir
    )


def _tree(root: Path) -> set[str]:
    return {str(path.relative_to(root)) for path in root.rglob("*")}


class _StubStore:
    """Stands in for the F02 store: only the product list that the check reads."""

    def __init__(self, products: tuple[Product, ...]) -> None:
        self._products = products

    def products(self) -> tuple[Product, ...]:
        return self._products


@pytest.mark.timing
def test_check_line_after_the_data_check(data_copy: Path) -> None:
    resources = CatalogResources()
    register_data_checks()
    register_catalog_checks(resources)
    before = _tree(Path.cwd())
    started = time.monotonic()
    lines = run_startup_checks(_settings(data_copy))
    assert lines == [*F01_LINES, DATA_LINE, INDEX_LINE, DONE]
    assert resources.index is not None
    assert len(resources.index) == 65
    assert time.monotonic() - started <= STARTUP_MAX_SECONDS
    assert _tree(Path.cwd()) == before


def test_embeddings_failure_stops_startup_without_leak(
    data_copy: Path, caplog: pytest.LogCaptureFixture
) -> None:
    resources = CatalogResources()
    register_data_checks()
    register_catalog_checks(resources, embeddings_factory=lambda settings: FailingEmbeddings())
    lines: list[str] = []
    with caplog.at_level(logging.DEBUG), pytest.raises(StartupError) as info:
        run_startup_checks(_settings(data_copy), on_result=lines.append)
    error = info.value
    assert error.message == INDEX_UNAVAILABLE
    assert not any(line.startswith("Índice de produtos") for line in lines)
    assert DONE not in lines
    assert error.__cause__ is None
    assert error.__context__ is None
    assert not leaks_secret(SENTINEL_KEY, error.message, str(error), caplog.text)
    assert resources.index is None


@pytest.mark.timing
def test_build_out_of_time_fails_closed(data_copy: Path) -> None:
    settings = _settings(data_copy)
    get_data_store(settings)  # the data check ran before: the store is already loaded
    gate = threading.Event()
    embeddings = BlockingFailingEmbeddings(gate)
    resources = CatalogResources()
    check = catalog_startup_check(resources, embeddings_factory=lambda settings: embeddings)
    context = StartupContext(settings, None, deadline=time.monotonic() + 0.05)
    started = time.monotonic()
    try:
        with pytest.raises(StartupError) as info:
            check.run(context)
        elapsed = time.monotonic() - started
        assert info.value.message == INDEX_UNAVAILABLE
        assert embeddings.entered.wait(timeout=5), "the build never reached the provider"
        assert elapsed < 2
        assert resources.index is None
    finally:
        gate.set()
    assert resources.index is None


def test_register_twice_is_refused() -> None:
    register_catalog_checks(CatalogResources())
    with pytest.raises(ValueError, match="already registered"):
        register_catalog_checks(CatalogResources())


def test_budget_and_name_follow_the_spec() -> None:
    check = catalog_startup_check(CatalogResources())
    assert check.name == "Índice de produtos"
    assert check.budget_seconds == PRODUCT_INDEX_BUDGET_SECONDS == 2.0


def test_unexpected_build_error_is_the_generic_startup_error(
    data_copy: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    settings = _settings(data_copy)
    # Specs the indexed text cannot read break the build outside the provider call: not a typed
    # provider failure, so the check answers with the generic start-up message.
    broken = dataclasses.replace(get_data_store(settings).get_product(95), specs=None)
    monkeypatch.setattr("sustenido_sdr.data.store.get_data_store", lambda _: _StubStore((broken,)))
    resources = CatalogResources()
    context = StartupContext(settings, None, deadline=time.monotonic() + 5)
    with caplog.at_level(logging.DEBUG), pytest.raises(StartupError) as info:
        catalog_startup_check(resources).run(context)
    assert info.value.message == UNEXPECTED_FAILURE
    assert resources.index is None
    assert "unexpected error" in caplog.text
