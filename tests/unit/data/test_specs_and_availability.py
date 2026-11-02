"""Specs parsed into dictionaries and availability derived from status and stock (Regra 3)."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from sustenido_sdr.data.models import Availability, ProductStatus
from sustenido_sdr.data.store import DataStore, load_data_store
from tests.unit.data.helpers import raw_rows, set_cell


def test_all_specs_are_dicts(store: DataStore) -> None:
    products = store.products()
    assert len(products) == 65
    for product in products:
        assert len(product.specs) > 0
        assert all(isinstance(k, str) and isinstance(v, str) for k, v in product.specs.items())


def test_specs_keys_vary_by_category(store: DataStore) -> None:
    guitar = store.get_product(95).specs
    assert {"top", "back_sides", "strings", "scale"} <= set(guitar)
    assert guitar["top"] == "Cedro Sólido"
    assert guitar["back_sides"] == "Sapele"
    assert guitar["strings"] == "steel"
    assert guitar["scale"] == "650mm"
    drums = store.get_product(139).specs
    assert drums["shells"] == "Maple"
    assert drums["pieces"] == "5"
    assert drums["hardware"] == "included"
    assert {"body", "neck", "strings", "color"} <= set(store.get_product(131).specs)


def test_invalid_specs_json_warns_and_empties(data_dir: Path) -> None:
    set_cell(data_dir, "products", "product_id", 95, "specs", '{"top": ')
    loaded = load_data_store(data_dir)
    assert len(loaded.products()) == 65
    assert dict(loaded.get_product(95).specs) == {}
    (warning,) = [i for i in loaded.quality_report.issues if i.code == "invalid_specs_json"]
    assert warning.table == "products"
    assert warning.ids == (95,)
    assert all(len(p.specs) > 0 for p in loaded.products() if p.product_id != 95)


def test_specs_that_are_not_a_flat_object_of_scalars_are_invalid(data_dir: Path) -> None:
    set_cell(data_dir, "products", "product_id", 81, "specs", '["a", "b"]')
    set_cell(data_dir, "products", "product_id", 82, "specs", '{"top": {"x": 1}}')
    loaded = load_data_store(data_dir)
    assert dict(loaded.get_product(81).specs) == {}
    assert dict(loaded.get_product(82).specs) == {}
    (warning,) = [i for i in loaded.quality_report.issues if i.code == "invalid_specs_json"]
    assert warning.ids == (81, 82)


def test_scalar_specs_values_become_text(data_dir: Path) -> None:
    set_cell(
        data_dir,
        "products",
        "product_id",
        81,
        "specs",
        '{"pieces": 5, "active": true, "weight": 1.5, "top": "Spruce"}',
    )
    specs = load_data_store(data_dir).get_product(81).specs
    assert dict(specs) == {"pieces": "5", "active": "true", "weight": "1.5", "top": "Spruce"}


def test_availability_counts(store: DataStore) -> None:
    counts = Counter(product.availability for product in store.products())
    assert counts == {
        Availability.AVAILABLE: 61,
        Availability.OUT_OF_STOCK: 1,
        Availability.DISCONTINUED: 2,
        Availability.COMING_SOON: 1,
    }
    by_availability = {
        a: sorted(p.product_id for p in store.products() if p.availability is a)
        for a in (Availability.OUT_OF_STOCK, Availability.DISCONTINUED, Availability.COMING_SOON)
    }
    assert by_availability == {
        Availability.OUT_OF_STOCK: [96],
        Availability.DISCONTINUED: [113, 136],
        Availability.COMING_SOON: [130],
    }


def test_availability_agrees_with_the_raw_rows(store: DataStore) -> None:
    for row in raw_rows("products"):
        product = store.get_product(int(row["product_id"]))
        stock = int(row["stock_quantity"])
        available = row["status"] == "active" and stock > 0
        assert (product.availability is Availability.AVAILABLE) is available


def test_status_and_stock_conflicts(store: DataStore) -> None:
    sold_out = store.get_product(96)
    assert (sold_out.status, sold_out.stock_quantity) == (ProductStatus.ACTIVE, 0)
    assert sold_out.availability is Availability.OUT_OF_STOCK
    upcoming = store.get_product(130)
    assert (upcoming.status, upcoming.stock_quantity) == (ProductStatus.COMING_SOON, 2)
    assert upcoming.availability is Availability.COMING_SOON
    discontinued = store.get_product(136)
    assert (discontinued.status, discontinued.stock_quantity) == (ProductStatus.DISCONTINUED, 13)
    assert discontinued.availability is Availability.DISCONTINUED
    assert store.get_product(113).availability is Availability.DISCONTINUED
    for product_id in (96, 130, 136):
        assert store.get_product(product_id).availability is not Availability.AVAILABLE
