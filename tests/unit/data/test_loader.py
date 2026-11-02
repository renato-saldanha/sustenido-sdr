"""Load and clean the CSVs: counts, encoding, types, domain violations (SVC-LOAD-*)."""

from __future__ import annotations

import dataclasses
from decimal import Decimal
from pathlib import Path

import pytest

from sustenido_sdr.data.models import DataLoadError, QualityIssue
from sustenido_sdr.data.store import DataStore, load_data_store
from tests.unit.data.helpers import (
    add_column,
    drop_column,
    drop_row,
    edit_rows,
    iter_strings,
    raw_rows,
    set_cell,
)

REPLACEMENT_CHARACTER = chr(0xFFFD)
UNREADABLE = (
    "Arquivo de dados não encontrado ou ilegível: {name}. "
    "Confira se o arquivo está na pasta de dados."
)
UNEXPECTED_FORMAT = (
    "Arquivo de dados com formato inesperado: {name}. Confira o cabeçalho do arquivo."
)
PRODUCTS_FILE = "desafio_tecnico_ai_eng - products.csv"
ORDERS_FILE = "desafio_tecnico_ai_eng - orders.csv"


def issues(store: DataStore, code: str) -> list[QualityIssue]:
    return [issue for issue in store.quality_report.issues if issue.code == code]


def test_loads_expected_row_counts(store: DataStore) -> None:
    assert dict(store.counts) == {
        "products": 65,
        "categories": 9,
        "promotions": 25,
        "customers": 50,
        "orders": 20,
        "order_items": 22,
    }
    assert issues(store, "row_count_mismatch") == []


def test_counts_match_the_raw_files(store: DataStore) -> None:
    for table, count in store.counts.items():
        assert count == len(raw_rows(table))


def test_loaded_text_has_no_replacement_character(store: DataStore) -> None:
    assert not any(REPLACEMENT_CHARACTER in text for text in iter_strings(store.products()))


def test_replacement_character_fails_naming_file(data_dir: Path) -> None:
    raw = next(row for row in raw_rows("products") if row["product_id"] == "81")
    set_cell(
        data_dir,
        "products",
        "product_id",
        81,
        "description",
        raw["description"] + REPLACEMENT_CHARACTER,
    )
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    assert error.value.message == UNREADABLE.format(name=PRODUCTS_FILE)


def test_missing_file_fails_naming_file(data_dir: Path) -> None:
    (data_dir / ORDERS_FILE).unlink()
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    assert error.value.message == UNREADABLE.format(name=ORDERS_FILE)


def test_non_utf8_file_fails_naming_file(data_dir: Path) -> None:
    path = data_dir / PRODUCTS_FILE
    path.write_bytes(path.read_text(encoding="utf-8").encode("latin-1"))
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    assert error.value.message == UNREADABLE.format(name=PRODUCTS_FILE)


def test_failure_does_not_keep_the_file_content_reachable(data_dir: Path) -> None:
    path = data_dir / "desafio_tecnico_ai_eng - customers.csv"
    path.write_bytes(path.read_text(encoding="utf-8").encode("latin-1"))
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    # Customers are personal data (Regra 11): no UnicodeDecodeError as cause or context.
    assert error.value.__cause__ is None
    assert error.value.__context__ is None


def test_structurally_malformed_csv_fails_naming_file(data_dir: Path) -> None:
    path = data_dir / ORDERS_FILE
    path.write_text("order_id,customer_id\n1,2,3,4,5,6,7,8,9\n", encoding="utf-8", newline="\n")
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    assert error.value.message == UNREADABLE.format(name=ORDERS_FILE)


def test_empty_file_fails_naming_file(data_dir: Path) -> None:
    (data_dir / ORDERS_FILE).write_text("", encoding="utf-8")
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    assert error.value.message == UNREADABLE.format(name=ORDERS_FILE)


def test_missing_column_fails_naming_file(data_dir: Path) -> None:
    drop_column(data_dir, "orders", "total_brl")
    with pytest.raises(DataLoadError) as error:
        load_data_store(data_dir)
    assert error.value.message == UNEXPECTED_FORMAT.format(name=ORDERS_FILE)


def test_extra_column_is_ignored(data_dir: Path) -> None:
    add_column(data_dir, "categories", "extra", "x")
    assert load_data_store(data_dir).counts["categories"] == 9


def test_row_count_difference_is_a_warning(data_dir: Path) -> None:
    drop_row(data_dir, "products", "product_id", 136)
    loaded = load_data_store(data_dir)
    assert loaded.counts["products"] == 64
    (mismatch,) = issues(loaded, "row_count_mismatch")
    assert mismatch.table == "products"
    assert "64" in mismatch.message
    assert "65" in mismatch.message


def test_prices_are_decimals_built_from_text(store: DataStore) -> None:
    price = store.get_product(81).price
    assert type(price) is Decimal
    assert price == Decimal("599.90")
    assert str(price) == "599.90"


def test_money_is_rounded_half_up_from_text(data_dir: Path) -> None:
    set_cell(data_dir, "products", "product_id", 81, "price_brl", "87.475")
    assert load_data_store(data_dir).get_product(81).price == Decimal("87.48")


def test_out_of_domain_row_is_discarded(data_dir: Path) -> None:
    set_cell(data_dir, "products", "product_id", 81, "price_brl", "abc")
    loaded = load_data_store(data_dir)
    assert loaded.get_product(81) is None
    (discarded,) = issues(loaded, "discarded_row")
    assert discarded.table == "products"
    assert discarded.ids == (81,)
    assert "price_brl" in discarded.message
    assert "abc" not in discarded.message


@pytest.mark.parametrize(
    ("table", "key_column", "key", "column", "value"),
    [
        ("products", "product_id", 81, "price_brl", "-1"),
        ("products", "product_id", 81, "price_brl", "NaN"),
        ("products", "product_id", 81, "stock_quantity", "-3"),
        ("products", "product_id", 81, "stock_quantity", "2.5"),
        ("products", "product_id", 81, "status", "archived"),
        ("products", "product_id", 81, "name", ""),
        ("promotions", "promotion_id", 12, "discount_percent", "100"),
        ("promotions", "promotion_id", 12, "discount_percent", "0"),
        ("promotions", "promotion_id", 12, "is_active", "2"),
        ("orders", "order_id", 4, "order_date", "15/10/2025"),
        ("orders", "order_id", 4, "status", "lost"),
        ("orders", "order_id", 4, "total_brl", "-5"),
        ("orders", "order_id", 8, "estimated_delivery", "amanha"),
        ("categories", "category_id", 5, "name", ""),
        ("customers", "customer_id", 2, "name", ""),
    ],
)
def test_each_domain_violation_discards_the_row(
    data_dir: Path, table: str, key_column: str, key: int, column: str, value: str
) -> None:
    set_cell(data_dir, table, key_column, key, column, value)
    loaded = load_data_store(data_dir)
    assert loaded.counts[table] == len(raw_rows(table)) - 1
    found = [i for i in issues(loaded, "discarded_row") if i.table == table]
    assert [(i.ids, column in i.message) for i in found] == [((key,), True)]


def test_order_item_with_zero_quantity_is_discarded(data_dir: Path) -> None:
    def zero_first(rows):
        rows[0]["quantity"] = "0"
        return rows

    edit_rows(data_dir, "order_items", zero_first)
    loaded = load_data_store(data_dir)
    assert loaded.counts["order_items"] == 21
    assert any(i.table == "order_items" for i in issues(loaded, "discarded_row"))


def test_duplicate_id_discards_all_rows(data_dir: Path) -> None:
    def duplicate(rows):
        return [*rows, next(row for row in rows if row["product_id"] == "81")]

    edit_rows(data_dir, "products", duplicate)
    loaded = load_data_store(data_dir)
    assert loaded.get_product(81) is None
    (duplicated,) = issues(loaded, "duplicate_id")
    assert duplicated.table == "products"
    assert duplicated.ids == (81,)
    assert loaded.counts["products"] == 64


def test_product_with_unknown_category_is_kept_without_category_name(data_dir: Path) -> None:
    set_cell(data_dir, "products", "product_id", 81, "category_id", "99")
    loaded = load_data_store(data_dir)
    product = loaded.get_product(81)
    assert product is not None
    assert product.category_name is None
    assert any(i.table == "products" for i in issues(loaded, "broken_reference"))


def test_records_are_read_only(store: DataStore) -> None:
    product = store.get_product(95)
    with pytest.raises(dataclasses.FrozenInstanceError):
        product.price = Decimal("1")  # type: ignore[misc]
    with pytest.raises(TypeError):
        product.specs["extra"] = "x"  # type: ignore[index]
    again = store.get_product(95)
    assert again.price == Decimal("2199.00")
    assert "extra" not in again.specs
