"""Name search: normalization, whole-token match, adherence and ordering (SVC-SEARCH-*)."""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import pytest

from sustenido_sdr.data.search import normalize_name
from sustenido_sdr.data.store import DataStore
from tests.unit.data.helpers import raw_rows


def match_id(store: DataStore, query: str) -> int | None:
    match = store.search_products(query).match
    return None if match is None else match.product_id


@pytest.mark.parametrize("query", ["Takamine GD20", "takamine gd 20", "gd20"])
def test_gd20_variants_return_product_95(store: DataStore, query: str) -> None:
    result = store.search_products(query)
    assert result.match is not None
    assert result.match.product_id == 95
    assert result.total >= 1
    assert result.candidates[0].product.product_id == 95


def test_martin_d28_main_and_secondary(store: DataStore) -> None:
    result = store.search_products("Martin D-28")
    assert result.match is not None
    assert result.match.product_id == 93
    ids = [candidate.product.product_id for candidate in result.candidates]
    assert 108 in ids
    assert ids.index(93) < ids.index(108)
    adherence = {c.product.product_id: c.adherence for c in result.candidates}
    assert adherence[93] == Fraction(1)
    assert adherence[108] == Fraction(1, 2)
    assert result.match.product_id != 108


def test_yamaha_returns_five_of_ten_in_order(store: DataStore) -> None:
    raw = [row for row in raw_rows("products") if "yamaha" in row["name"].lower().split()]
    assert len(raw) == 10
    expected = sorted(raw, key=lambda row: (Decimal(row["price_brl"]), int(row["product_id"])))
    result = store.search_products("Yamaha")
    assert result.match is None
    assert result.total == 10
    assert [c.product.product_id for c in result.candidates] == [
        int(row["product_id"]) for row in expected[:5]
    ]
    assert [c.product.product_id for c in result.candidates] == [81, 87, 82, 92, 114]
    assert all(c.adherence == 1 for c in result.candidates)


@pytest.mark.parametrize("query", ["VIOLÃO takamine GD-20", "takaminegd20"])
def test_accents_case_hyphen_and_joined_terms(store: DataStore, query: str) -> None:
    assert match_id(store, query) == 95


def test_category_term_counts_for_its_products(store: DataStore) -> None:
    with_category = store.search_products("violão yamaha")
    without = store.search_products("yamaha")
    first_ids = [c.product.product_id for c in with_category.candidates]
    # Yamaha acoustic guitars (category 5) come ahead of the other Yamaha products.
    assert first_ids[0] in {81, 82, 87}
    assert all(c.product.category_id == 5 for c in with_category.candidates[:3])
    assert with_category.total > without.total


def test_category_term_alone_matches_the_whole_category(store: DataStore) -> None:
    result = store.search_products("violões")
    assert result.total == sum(1 for row in raw_rows("products") if row["category_id"] == "5")
    assert all(c.product.category_id == 5 for c in result.candidates)


def test_stopwords_are_ignored(store: DataStore) -> None:
    assert match_id(store, "o takamine gd20") == 95
    assert match_id(store, "um takamine gd20 de") == 95
    assert store.search_products("o de a").total == 0


def test_no_prefix_or_substring_match(store: DataStore) -> None:
    assert store.search_products("strato").total == 0
    ids = [c.product.product_id for c in store.search_products("d28").candidates]
    assert 108 not in ids
    assert store.search_products("takamnie").total == 0


@pytest.mark.parametrize("query", ["Steinway Modelo D", "strato", "", "   ", "!!!"])
def test_unknown_product_returns_empty(store: DataStore, query: str) -> None:
    result = store.search_products(query)
    assert result.match is None
    assert result.candidates == ()
    assert result.total == 0


def test_candidates_are_capped_at_five_with_the_real_total(store: DataStore) -> None:
    result = store.search_products("violão")
    assert len(result.candidates) == 5
    assert result.total > 5


def test_adherence_is_an_exact_fraction(store: DataStore) -> None:
    result = store.search_products("martin d28 zzz")
    assert {c.adherence for c in result.candidates} <= {Fraction(2, 3), Fraction(1, 3)}


def test_normalize_name_rules() -> None:
    assert normalize_name("Violão Takamine GD-20") == "violao takamine gd20"
    assert normalize_name("  Ukulele   Concert ") == "ukulele concert"
    assert normalize_name("Fender '50s Stratocaster") == "fender 50s stratocaster"
    assert normalize_name("Kala KA–ABP/CTG") == "kala kaabp ctg"
    assert normalize_name("Instrumentos de Sopro (Madeiras)") == "instrumentos de sopro madeiras"
    assert normalize_name("ÇÃO") == "cao"
    assert normalize_name("") == ""
