"""Orders with items, totals from `total_brl` and Portuguese labels (SVC-ORDERS-*)."""

from __future__ import annotations

import dataclasses
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from sustenido_sdr.data.models import Order, OrderStatus
from sustenido_sdr.data.store import DataStore, load_data_store
from tests.unit.data.helpers import drop_row, raw_row, raw_rows, set_cell


def order_of(store: DataStore, order_id: int) -> Order:
    order = store.get_order(order_id)
    assert order is not None
    return order


def test_totals_come_from_total_brl(store: DataStore) -> None:
    for order_id, expected, items_sum in ((3, "3450.00", "3498.00"), (20, "1400.00", "1488.00")):
        total = order_of(store, order_id).total
        assert type(total) is Decimal
        assert total == Decimal(expected)
        assert total != Decimal(items_sum)
    (item,) = order_of(store, 3).items
    assert (item.product_id, item.product_name, item.quantity) == (
        130,
        "Kala KA-ABP-CTG Barítono Cedar",
        2,
    )


def test_every_total_equals_the_raw_total_brl(store: DataStore) -> None:
    for row in raw_rows("orders"):
        order = order_of(store, int(row["order_id"]))
        assert order.total == Decimal(row["total_brl"]).quantize(Decimal("0.01"))


def test_order_8_fields(store: DataStore) -> None:
    order = order_of(store, 8)
    assert order.status is OrderStatus.SHIPPED
    assert order.status_label == "enviado"
    assert order.order_date == date(2026, 2, 15)
    assert order.estimated_delivery == date(2026, 2, 28)
    assert order.total == Decimal("349.90")
    assert order.payment_label == "débito"
    assert order.tracking_code == "BRJL5544332BR"
    (item,) = order.items
    assert (item.product_id, item.product_name, item.quantity) == (
        120,
        "Kala KA-C Concert Mogno",
        1,
    )


def test_order_20_items_and_notes(store: DataStore) -> None:
    order = order_of(store, 20)
    assert order.status is OrderStatus.CANCELLED
    assert order.status_label == "cancelado"
    assert order.notes == "Endereço de entrega inválido informado pelo cliente"
    assert [(i.product_id, i.product_name, i.quantity) for i in order.items] == [
        (107, "Shelby SGD-195E Elétrico Aço Sunburst", 1),
        (84, "Giannini GN-15 Nylon Cedr Natural", 1),
    ]
    assert order.payment_label == "cartão de crédito em 3 vezes"


def test_order_without_tracking_and_delivery(store: DataStore) -> None:
    order = order_of(store, 9)
    assert order.status is OrderStatus.CONFIRMED
    assert order.status_label == "confirmado"
    assert order.tracking_code is None
    assert order.estimated_delivery is None
    assert order.notes is None


def test_status_and_payment_labels(store: DataStore) -> None:
    assert (order_of(store, 1).status_label, order_of(store, 1).payment_label) == (
        "entregue",
        "PIX",
    )
    assert order_of(store, 3).payment_label == "cartão de crédito em 12 vezes"
    assert order_of(store, 4).payment_label == "boleto"
    assert order_of(store, 13).status_label == "pendente"


def test_labels_cover_every_order_in_the_raw_data(store: DataStore) -> None:
    for row in raw_rows("orders"):
        order = order_of(store, int(row["order_id"]))
        assert order.payment_label is not None
        assert order.payment_method == row["payment_method"]
    assert not [i for i in store.quality_report.issues if i.code == "unknown_payment_method"]


def test_items_match_the_raw_rows(store: DataStore) -> None:
    raw = raw_rows("order_items")
    for order_id in range(1, 21):
        expected = [
            (int(r["product_id"]), int(r["quantity"]))
            for r in raw
            if r["order_id"] == str(order_id)
        ]
        got = [(i.product_id, i.quantity) for i in order_of(store, order_id).items]
        assert got == expected


@pytest.mark.parametrize("order_id", [21, 0, -1])
def test_unknown_order_returns_none(store: DataStore, order_id: int) -> None:
    assert store.get_order(order_id) is None
    assert store.order_owner(order_id) is None


def test_order_has_no_customer_fields(store: DataStore) -> None:
    names = {field.name for field in dataclasses.fields(Order)}
    assert names == {
        "order_id",
        "order_date",
        "status",
        "status_label",
        "total",
        "payment_method",
        "payment_label",
        "tracking_code",
        "estimated_delivery",
        "notes",
        "items",
    }
    assert not any(n in names for n in ("customer_id", "name", "phone", "email", "city"))


def test_unknown_payment_method_has_no_label_and_warns(data_dir: Path) -> None:
    set_cell(data_dir, "orders", "order_id", 1, "payment_method", "cheque")
    loaded = load_data_store(data_dir)
    assert loaded.get_order(1).payment_label is None
    (warning,) = [i for i in loaded.quality_report.issues if i.code == "unknown_payment_method"]
    assert warning.ids == (1,)
    assert "cheque" not in warning.message


def test_credit_label_for_one_installment(data_dir: Path) -> None:
    set_cell(data_dir, "orders", "order_id", 1, "payment_method", "credit_1x")
    assert load_data_store(data_dir).get_order(1).payment_label == "cartão de crédito em 1 vez"


def test_order_item_with_unknown_product_keeps_the_line_without_a_name(data_dir: Path) -> None:
    drop_row(data_dir, "products", "product_id", 130)
    loaded = load_data_store(data_dir)
    assert [(i.product_id, i.product_name) for i in loaded.get_order(3).items] == [(130, None)]


def test_order_item_of_unknown_order_is_discarded(data_dir: Path) -> None:
    drop_row(data_dir, "orders", "order_id", 3)
    loaded = load_data_store(data_dir)
    assert loaded.get_order(3) is None
    assert loaded.counts["order_items"] == 21
    assert any(
        i.table == "order_items" and i.code == "broken_reference"
        for i in loaded.quality_report.issues
    )


def test_order_with_unknown_customer_is_kept_without_owner(data_dir: Path) -> None:
    set_cell(data_dir, "orders", "order_id", 8, "customer_id", "999")
    loaded = load_data_store(data_dir)
    assert loaded.get_order(8) is not None
    assert loaded.order_owner(8) is None
    assert any(
        i.table == "orders" and i.code == "broken_reference" for i in loaded.quality_report.issues
    )


def test_order_8_raw_row_is_the_oracle(store: DataStore) -> None:
    row = raw_row("orders", "order_id", 8)
    order = order_of(store, 8)
    assert order.estimated_delivery == date.fromisoformat(row["estimated_delivery"])
