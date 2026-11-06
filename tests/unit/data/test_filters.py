"""Category resolution and filter search (SVC-FILTER-*, SVC-VOCABULARY-01)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from sustenido_sdr.data.models import Availability
from sustenido_sdr.data.store import DataStore
from tests.unit.data.helpers import iter_strings, raw_rows

REPLACEMENT_CHARACTER = chr(0xFFFD)


def ids(products) -> list[int]:
    return [product.product_id for product in products]


def test_violoes_available_up_to_1000(store: DataStore) -> None:
    result = store.filter_products(
        category="violões", availability=Availability.AVAILABLE, max_price=Decimal("1000")
    )
    assert ids(result.products) == [83, 85, 89, 88, 81, 84, 87, 86, 107, 82, 91, 112]
    assert result.products[0].price == Decimal("429.90")
    prices = [product.price for product in result.products]
    assert prices == sorted(prices)
    assert all(
        p.category_id == 5 and p.availability is Availability.AVAILABLE for p in result.products
    )
    assert not {96, 113} & set(ids(result.products))
    assert not result.unknown_category


def test_violoes_filter_matches_the_raw_files(store: DataStore) -> None:
    raw = [
        row
        for row in raw_rows("products")
        if row["category_id"] == "5"
        and row["status"] == "active"
        and int(row["stock_quantity"]) > 0
        and Decimal(row["price_brl"]) <= Decimal("1000")
    ]
    expected = sorted(raw, key=lambda row: (Decimal(row["price_brl"]), int(row["product_id"])))
    result = store.filter_products(
        category=5, availability=Availability.AVAILABLE, max_price=Decimal("1000")
    )
    assert ids(result.products) == [int(row["product_id"]) for row in expected]


@pytest.mark.parametrize(
    ("term", "expected"),
    [
        ("guitarra", 1),
        ("baixo", 2),
        ("bateria", 3),
        ("teclado", 4),
        ("violão", 5),
        ("ukulele", 9),
        ("Guitarras", 1),
        ("PIANO", 4),
    ],
)
def test_category_synonyms_resolve(store: DataStore, term: str, expected: int) -> None:
    resolved = store.resolve_category(term)
    assert [category.category_id for category in resolved] == [expected]


def test_empty_categories_resolve_with_zero_products(store: DataStore) -> None:
    (violins,) = store.resolve_category("violinos")
    assert violins.category_id == 8
    assert violins.is_empty
    assert violins.product_count == 0
    winds = store.resolve_category("sopros")
    assert [c.category_id for c in winds] == [6, 7]
    assert all(c.is_empty for c in winds)


def test_ambiguous_and_multiple_terms(store: DataStore) -> None:
    assert [c.category_id for c in store.resolve_category("contrabaixo")] == [2, 8]
    assert [c.category_id for c in store.resolve_category("violão e guitarra")] == [1, 5]
    assert [c.category_id for c in store.resolve_category("Cordas Orquestrais")] == [8]
    assert [c.category_id for c in store.resolve_category("cordas")] == []


def test_unknown_category_is_flagged(store: DataStore) -> None:
    assert store.resolve_category("acordeão") == ()
    result = store.filter_products(category="acordeão")
    assert result.products == ()
    assert result.categories == ()
    assert result.unknown_category is True


def test_filter_in_an_empty_category(store: DataStore) -> None:
    result = store.filter_products(category="violinos")
    assert result.products == ()
    assert [c.category_id for c in result.categories] == [8]
    assert result.unknown_category is False


def test_filter_by_category_id(store: DataStore) -> None:
    assert store.filter_products(category=99).unknown_category is True
    assert store.filter_products(category=8).unknown_category is False


def test_price_bounds_are_inclusive_on_table_price(store: DataStore) -> None:
    price = store.get_product(95).price
    exact = store.filter_products(min_price=price, max_price=price)
    assert 95 in ids(exact.products)
    assert all(p.price == price for p in exact.products)
    below = store.filter_products(
        min_price=price + Decimal("0.01"), max_price=price + Decimal("0.01")
    )
    assert 95 not in ids(below.products)


def test_min_above_max_returns_empty(store: DataStore) -> None:
    result = store.filter_products(min_price=Decimal("2000"), max_price=Decimal("1000"))
    assert result.products == ()
    assert result.unknown_category is False


def test_no_filter_returns_every_product_by_price(store: DataStore) -> None:
    result = store.filter_products()
    assert len(result.products) == 65
    keys = [(p.price, p.product_id) for p in result.products]
    assert keys == sorted(keys)
    assert result.categories == ()


def test_availability_filter(store: DataStore) -> None:
    sold_out = store.filter_products(availability=Availability.OUT_OF_STOCK)
    assert ids(sold_out.products) == [96]
    coming = store.filter_products(availability=Availability.COMING_SOON)
    assert ids(coming.products) == [130]


def test_categories_list_has_nine_with_counts(store: DataStore) -> None:
    categories = store.categories()
    assert [c.category_id for c in categories] == list(range(1, 10))
    raw = raw_rows("products")
    for category in categories:
        expected = sum(1 for row in raw if row["category_id"] == str(category.category_id))
        assert category.product_count == expected
    assert {c.category_id for c in categories if c.is_empty} == {6, 7, 8}


def test_vocabulary(store: DataStore) -> None:
    vocabulary = store.catalog_vocabulary()
    assert len(vocabulary.product_names) == 65
    assert "Takamine GD20 Dreadnought Natural" in vocabulary.product_names
    assert len(vocabulary.category_names) == 9
    assert set(vocabulary.empty_category_names) == {
        "Instrumentos de Sopro (Madeiras)",
        "Instrumentos de Sopro (Metais)",
        "Cordas Orquestrais",
    }
    assert vocabulary.category_synonyms["violao"] == (5,)
    assert vocabulary.category_synonyms["sopros"] == (6, 7)


def test_catalog_text_has_no_replacement_character(store: DataStore) -> None:
    records = [*store.products(), *store.categories(), store.catalog_vocabulary()]
    assert not any(REPLACEMENT_CHARACTER in text for text in iter_strings(records))
