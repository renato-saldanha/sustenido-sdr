"""In-memory product index: indexed text, ranking and typed failures (SVC-OPEN-03).

Regra 1: the indexed text never carries price, stock, availability or promotion, and the search
returns ids only. Regra 14: a provider failure leaves neither its text nor a cause behind.
"""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path
from types import MappingProxyType

import pytest

from sustenido_sdr.catalog.index import ProductIndexError, build_product_index
from sustenido_sdr.config import load_settings
from sustenido_sdr.data.models import Product
from sustenido_sdr.data.store import DataStore
from sustenido_sdr.providers import build_embeddings
from tests.conftest import SENTINEL_KEY, leaks_secret
from tests.unit.catalog.helpers import (
    ConstantEmbeddings,
    FailingEmbeddings,
    FailingQueryEmbeddings,
    KeywordEmbeddings,
    raw_product,
)

PRODUCT_COUNT = 65
AVAILABILITY_PHRASES = (
    "disponível no momento",
    "temporariamente indisponível",
    "não faz mais parte do catálogo",
    "ainda não está disponível para venda",
)


def _snapshot(*roots: Path) -> dict[str, tuple[int, int]]:
    found = {}
    for root in roots:
        for path in root.rglob("*"):
            stat = path.stat()
            found[str(path)] = (stat.st_size, stat.st_mtime_ns)
    return found


def _assert_clean(error: BaseException) -> None:
    assert error.__cause__ is None
    assert error.__context__ is None
    assert not leaks_secret(SENTINEL_KEY, str(error), repr(error))


def test_index_holds_all_products_in_memory(
    store: DataStore, store_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from langchain_core.vectorstores import InMemoryVectorStore

    def refuse_dump(self: object, path: str) -> None:
        raise AssertionError("the index must never be dumped to disk")

    monkeypatch.setattr(InMemoryVectorStore, "dump", refuse_dump)
    embeddings = KeywordEmbeddings()
    watched = (Path.cwd(), store_dir)
    before = _snapshot(*watched)
    index = build_product_index(store.products(), embeddings)
    assert len(index) == PRODUCT_COUNT
    assert len(embeddings.document_calls) == 1
    assert len(embeddings.document_calls[0]) == PRODUCT_COUNT
    assert _snapshot(*watched) == before


def test_indexed_text_has_no_price_stock_or_availability(store: DataStore) -> None:
    embeddings = KeywordEmbeddings()
    build_product_index(store.products(), embeddings)
    (texts,) = embeddings.document_calls
    for product, text in zip(store.products(), texts, strict=True):
        row = raw_product(product.product_id)
        assert "R$" not in text
        assert row["price_brl"] not in text, product.product_id
        assert "estoque" not in text.lower()
        for phrase in AVAILABILITY_PHRASES:
            assert phrase not in text


def test_indexed_text_is_name_category_description_and_specs(store: DataStore) -> None:
    embeddings = KeywordEmbeddings()
    build_product_index([store.get_product(95)], embeddings)
    row = raw_product(95)
    assert embeddings.document_calls == [
        [
            f"{row['name']}. Categoria: Violões. {row['description']} Especificações: "
            "tampo: Cedro Sólido; fundo e laterais: Sapele; braço: Mogno; cordas: aço; "
            "escala: 650mm; eletroacústico: não; cor: Natural"
        ]
    ]


def _synthetic(base: Product, product_id: int, name: str) -> Product:
    return dataclasses.replace(
        base, product_id=product_id, name=name, description="", specs=MappingProxyType({})
    )


def test_ranked_ids_by_similarity_then_id(store: DataStore) -> None:
    base = store.get_product(95)
    products = [
        _synthetic(base, 203, "Ukulele soprano"),
        _synthetic(base, 201, "Violão nylon"),
        _synthetic(base, 202, "Ukulele soprano"),
        _synthetic(base, 204, "Bateria"),
    ]
    index = build_product_index(products, KeywordEmbeddings())
    # 203 and 202 have the query's vector (similarity 1, tie broken by the lower id). Without a
    # shared word, the constant dimension decides: 0,01 / (|q|·|d|), higher for the shorter 204.
    assert index.ranked_ids("ukulele soprano") == (202, 203, 204, 201)
    tied = build_product_index(products, ConstantEmbeddings())
    assert tied.ranked_ids("qualquer coisa") == (201, 202, 203, 204)


def test_blank_query_skips_embeddings(store: DataStore) -> None:
    embeddings = KeywordEmbeddings()
    index = build_product_index(store.products(), embeddings)
    assert index.ranked_ids("") == ()
    assert index.ranked_ids("   ") == ()
    assert index.ranked_ids("\n\t") == ()
    assert embeddings.queries == []


def test_search_failure_is_typed_without_cause(
    store: DataStore, caplog: pytest.LogCaptureFixture
) -> None:
    index = build_product_index(store.products(), FailingQueryEmbeddings())
    with caplog.at_level(logging.DEBUG), pytest.raises(ProductIndexError) as info:
        index.ranked_ids("violão bom pra criança?")
    _assert_clean(info.value)
    assert "RuntimeError" in caplog.text
    assert not leaks_secret(SENTINEL_KEY, caplog.text)


def test_build_failure_is_typed_without_cause(
    store: DataStore, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG), pytest.raises(ProductIndexError) as info:
        build_product_index(store.products(), FailingEmbeddings())
    _assert_clean(info.value)
    warnings = [record for record in caplog.records if record.levelno == logging.WARNING]
    assert [record.name for record in warnings] == ["sustenido_sdr.catalog.index"]
    assert not leaks_secret(SENTINEL_KEY, caplog.text)


def test_fake_mode_embeddings_build_the_index(
    store: DataStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    index = build_product_index(store.products(), build_embeddings(load_settings(env_file=None)))
    assert len(index) == PRODUCT_COUNT
    ranked = index.ranked_ids("violão para iniciante")
    assert sorted(ranked) == [product.product_id for product in store.products()]
