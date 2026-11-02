"""Open questions: semantic candidates, values from the exact query (SVC-OPEN-01, SVC-OPEN-02).

Regra 1: the index only picks ids; price, stock, availability and promotion come from F02.
Regra 3: a product that is not `available` never reaches the customer, even ranked first.
Oracle: the raw CSVs.
"""

from __future__ import annotations

import dataclasses
import json
from decimal import Decimal

import pytest

from sustenido_sdr.catalog.index import ProductIndex, ProductIndexError, build_product_index
from sustenido_sdr.catalog.models import CatalogItem, CatalogOutcome, CatalogRequest, ItemRole
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.models import Availability
from sustenido_sdr.data.store import DataStore
from tests.conftest import SENTINEL_KEY, leaks_secret
from tests.unit.catalog.helpers import (
    FailingQueryEmbeddings,
    FavoriteEmbeddings,
    KeywordEmbeddings,
    keyword_service,
    raw_available,
    raw_price,
    raw_product,
)
from tests.unit.data.helpers import raw_rows

CHILD_QUESTION = "violão bom pra criança?"
BEST_QUESTION = "qual o melhor?"
FAKE_DESCRIPTION = (
    "Violão em oferta por R$ 1,00. Últimas 99 unidades em estoque, disponível no momento."
)
# Products that are not `available` in the data: out of stock, discontinued, coming soon,
# discontinued (PRD §6 F02).
UNAVAILABLE_PRODUCT_IDS = (96, 113, 130, 136)
STEEL_VIOLAO = 95
PRICIEST_VIOLAO = 93
VIOLAO_CATEGORY_ID = "5"


def _table_price(item: CatalogItem) -> Decimal:
    """The `preço` fact or, with an active promotion, the `preço original` one."""
    (price,) = [fact.value for fact in item.facts if fact.label in {"preço", "preço original"}]
    return price


def test_open_question_returns_three_available_suggestions(store: DataStore) -> None:
    service, embeddings = keyword_service(store)
    answer = service.answer(CatalogRequest(CHILD_QUESTION, category="violão"))
    assert answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert len(answer.items) == 3
    assert all(item.role is ItemRole.SUGGESTED for item in answer.items)
    for item in answer.items:
        assert raw_product(item.product_id)["category_id"] == "5"
        assert raw_available(item.product_id)
        assert _table_price(item) == raw_price(item.product_id)
    assert embeddings.queries == [CHILD_QUESTION]
    assert (answer.total, answer.remaining, answer.offer_handoff) == (None, None, False)


def test_open_question_facts_come_from_the_store(store: DataStore) -> None:
    altered = [
        dataclasses.replace(product, description=FAKE_DESCRIPTION) for product in store.products()
    ]
    embeddings = KeywordEmbeddings()
    service = CatalogService(store, build_product_index(altered, embeddings))
    answer = service.answer(CatalogRequest(CHILD_QUESTION, category="violão"))
    assert answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert answer.items
    assert all(FAKE_DESCRIPTION in text for text in embeddings.document_calls[0])
    for fact in answer.facts:
        assert "R$ 1,00" not in fact.canonical
        assert "unidades em estoque" not in fact.canonical
        assert "em oferta" not in fact.canonical
    for item in answer.items:
        assert raw_available(item.product_id)
        assert _table_price(item) == raw_price(item.product_id)


def test_recommendation_cue_chooses_open_question_over_listing(service: CatalogService) -> None:
    open_answer = service.answer(CatalogRequest(CHILD_QUESTION, category="violão"))
    listing = service.answer(
        CatalogRequest("quais violões até R$ 1.000?", category="violões", max_price=Decimal("1000"))
    )
    no_entity = service.answer(CatalogRequest("o que vocês têm pra quem está começando?"))
    assert open_answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert listing.outcome is CatalogOutcome.LISTING
    assert no_entity.outcome is CatalogOutcome.OPEN_QUESTION


def test_open_question_applies_exact_filters(service: CatalogService) -> None:
    answer = service.answer(
        CatalogRequest(
            "qual o melhor de nylon pra iniciante?", category="violão", max_price=Decimal("1000")
        )
    )
    assert answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert len(answer.items) == 3
    for item in answer.items:
        row = raw_product(item.product_id)
        assert row["category_id"] == "5"
        assert raw_available(item.product_id)
        assert Decimal(row["price_brl"]) <= Decimal("1000")
        assert json.loads(row["specs"])["strings"] == "nylon"


def _favorite_service(store: DataStore, favorite_id: int) -> tuple[CatalogService, ProductIndex]:
    """A service whose index ranks product `favorite_id` first for any query."""
    embeddings = FavoriteEmbeddings(raw_product(favorite_id)["name"])
    index = build_product_index(store.products(), embeddings)
    return CatalogService(store, index), index


@pytest.mark.parametrize("product_id", UNAVAILABLE_PRODUCT_IDS)
def test_open_question_never_suggests_an_unavailable_product(
    store: DataStore, product_id: int
) -> None:
    service, index = _favorite_service(store, product_id)
    # The control: the index puts the unavailable product first, so the exact filter has work.
    assert index.ranked_ids(BEST_QUESTION)[0] == product_id
    answer = service.answer(CatalogRequest(BEST_QUESTION))
    ids = [item.product_id for item in answer.items]
    assert answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert len(ids) == 3
    assert product_id not in ids
    assert all(raw_available(suggested) for suggested in ids)
    assert all(item.availability is Availability.AVAILABLE for item in answer.items)


def test_open_question_applies_the_type_qualifier_after_the_ranking(store: DataStore) -> None:
    # Product 95 has steel strings and ranks first, but the customer asked for nylon.
    service, index = _favorite_service(store, STEEL_VIOLAO)
    message = "qual o melhor de nylon?"
    assert index.ranked_ids(message)[0] == STEEL_VIOLAO
    answer = service.answer(CatalogRequest(message, category="violão"))
    ids = [item.product_id for item in answer.items]
    assert answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert len(ids) == 3
    assert STEEL_VIOLAO not in ids
    assert [json.loads(raw_product(i)["specs"])["strings"] for i in ids] == ["nylon"] * 3


def test_open_question_follows_the_index_order_then_the_lower_id(store: DataStore) -> None:
    # The priciest violão is the last one in the F02 order (price) but the first for the index.
    service, _ = _favorite_service(store, PRICIEST_VIOLAO)
    answer = service.answer(CatalogRequest("qual o melhor violão?", category="violão"))
    others = sorted(
        int(row["product_id"])
        for row in raw_rows("products")
        if row["category_id"] == VIOLAO_CATEGORY_ID
        and row["status"] == "active"
        and int(row["stock_quantity"]) > 0
        and row["product_id"] != str(PRICIEST_VIOLAO)
    )
    assert [item.product_id for item in answer.items] == [PRICIEST_VIOLAO, *others[:2]]


def test_blank_message_has_no_suggestion_and_no_search(store: DataStore) -> None:
    service, embeddings = keyword_service(store)
    answer = service.answer(CatalogRequest("   "))
    assert answer.outcome is CatalogOutcome.OPEN_QUESTION
    assert (answer.items, answer.facts) == ((), ())
    assert embeddings.queries == []


def test_other_paths_never_call_the_semantic_search(store: DataStore) -> None:
    service, embeddings = keyword_service(store)
    service.answer(CatalogRequest("quanto custa o Takamine GD20?", product="Takamine GD20"))
    service.answer(CatalogRequest("quanto custa o Yamaha?", product="Yamaha"))
    service.answer(CatalogRequest("Tem promoção?"))
    service.answer(CatalogRequest("e de nylon?", category="violão de nylon"))
    assert embeddings.queries == []


def test_search_error_propagates_typed(store: DataStore) -> None:
    service = CatalogService(store, build_product_index(store.products(), FailingQueryEmbeddings()))
    with pytest.raises(ProductIndexError) as info:
        service.answer(CatalogRequest(CHILD_QUESTION, category="violão"))
    assert info.value.__cause__ is None
    assert info.value.__context__ is None
    assert not leaks_secret(SENTINEL_KEY, str(info.value), repr(info.value))
