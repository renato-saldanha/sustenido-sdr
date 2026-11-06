"""Promotions: active ones, inactive ones and the best active, never stacked (SVC-PROMOTIONS-*)."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from sustenido_sdr.data.store import DataStore, load_data_store
from tests.unit.data.helpers import raw_rows, set_cell


def test_active_promotions_are_exactly_four(store: DataStore) -> None:
    active = store.active_promotions()
    assert [(p.product_id, p.discount_percent) for p in active] == [
        (127, Decimal(10)),
        (121, Decimal(20)),
        (90, Decimal(18)),
        (94, Decimal(8)),
    ]
    assert all(p.is_active for p in active)
    raw_active = [row for row in raw_rows("promotions") if row["is_active"] == "1"]
    assert [p.promotion_id for p in active] == [int(row["promotion_id"]) for row in raw_active]


def test_inactive_promotions_of_93_are_queryable(store: DataStore) -> None:
    promotions = store.promotions_for(93)
    assert {(p.promotion_id, p.discount_percent) for p in promotions} == {
        (6, Decimal(15)),
        (23, Decimal(10)),
    }
    assert [p.description for p in promotions] == ["Promoção de Páscoa"] * 2
    assert not any(p.is_active for p in promotions)
    assert store.active_promotion(93) is None


def test_best_active_promotion_without_stacking(data_dir: Path) -> None:
    set_cell(data_dir, "promotions", "promotion_id", 6, "is_active", "1")
    set_cell(data_dir, "promotions", "promotion_id", 23, "is_active", "1")
    loaded = load_data_store(data_dir)
    best = loaded.active_promotion(93)
    assert best is not None
    assert (best.promotion_id, best.discount_percent) == (6, Decimal(15))
    everything = [*loaded.promotions_for(93), *loaded.active_promotions()]
    assert all(p.discount_percent != Decimal(25) for p in everything)
    assert [p.product_id for p in loaded.active_promotions()].count(93) == 1
    # Active ones first, then by percentage (the 15% before the 10%).
    assert [p.promotion_id for p in loaded.promotions_for(93)] == [6, 23]


def test_tie_goes_to_the_lowest_promotion_id(data_dir: Path) -> None:
    set_cell(data_dir, "promotions", "promotion_id", 6, "is_active", "1")
    set_cell(data_dir, "promotions", "promotion_id", 23, "is_active", "1")
    set_cell(data_dir, "promotions", "promotion_id", 23, "discount_percent", "15")
    loaded = load_data_store(data_dir)
    assert loaded.active_promotion(93).promotion_id == 6


def test_product_without_promotions(store: DataStore) -> None:
    assert store.promotions_for(81) == ()
    assert store.active_promotion(81) is None


def test_unknown_product_has_no_promotions(store: DataStore) -> None:
    assert store.promotions_for(0) == ()
    assert store.promotions_for(-1) == ()
    assert store.active_promotion(9999) is None


def test_promotion_of_unknown_product_is_discarded(data_dir: Path) -> None:
    from tests.unit.data.helpers import drop_row

    drop_row(data_dir, "products", "product_id", 127)
    loaded = load_data_store(data_dir)
    assert loaded.promotions_for(127) == ()
    (broken,) = [
        i
        for i in loaded.quality_report.issues
        if i.code == "broken_reference" and i.table == "promotions"
    ]
    assert 12 in broken.ids
    assert loaded.counts["promotions"] == 24
