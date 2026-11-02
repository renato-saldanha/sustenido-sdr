"""Privacy sweeps of the 20 orders, and the phone kept only in memory (SVC-STATUS-04,
SVC-DETAILS-04, SVC-VERIFY-03).

Red zone (Regras 8, 10 and 11). The oracle is the raw CSVs of the data copy, read by the test;
failure messages name only the order number and the kind of data found, never the value.
"""

from __future__ import annotations

import logging
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from sustenido_sdr.orders import OrderOutcome
from tests.unit.data.helpers import Row, read_rows
from tests.unit.orders.conftest import (
    CUSTOMER_2_PHONE,
    CUSTOMER_14_PHONE,
    ORDER_IDS,
    Owner,
    contact_findings,
    fold,
    name_tokens,
    raw_state,
    result_texts,
    words,
)
from tests.unit.session.conftest import files_containing

FIRST_NAME_LABEL = "primeiro nome do cliente"
STATUS_LABELS = {
    "delivered": "entregue",
    "shipped": "enviado",
    "confirmed": "confirmado",
    "pending": "pendente",
    "cancelled": "cancelado",
}
STATE_KEYS = {
    "version",
    "verified_customer_id",
    "verified_at",
    "wrong_phone_attempts",
    "verification_blocked",
    "pending_order_id",
    "pending_order_at",
    "recent_product_ids",
    "introduced",
}


def brl(text: str) -> str:
    """`"3450"` -> `R$ 3.450,00`, written by the test (independent of the code under test)."""
    cents = Decimal(text).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    integer, _, fraction = f"{cents:f}".partition(".")
    return f"R$ {int(integer):,}".replace(",", ".") + f",{fraction}"


def payment_label(method: str) -> str:
    """The Portuguese name of the payment method, as the PRD states it."""
    if method.startswith("credit_"):
        return f"cartão de crédito em {method.removeprefix('credit_').removesuffix('x')} vezes"
    return {"pix": "PIX", "debit": "débito", "boleto": "boleto"}[method]


def level_2_fields_found(texts: list[str], row: Row, item_names: list[str]) -> list[str]:
    """The kinds of level 2 data of this order (from the CSV) found in the texts."""
    found = []
    folded = [fold(text) for text in texts]
    if any(fold(name) in text for name in item_names for text in folded):
        found.append("item")
    total = brl(row["total_brl"])
    plain_total = f"{Decimal(row['total_brl']).quantize(Decimal('0.01')):f}"
    if any(total in text or plain_total in text for text in texts):
        found.append("total")
    payment = words(payment_label(row["payment_method"]))
    if any(payment <= words(text) for text in texts):
        found.append("payment")
    if row["tracking_code"] and any(row["tracking_code"] in text for text in texts):
        found.append("tracking")
    if row["notes"] and any(fold(row["notes"]) in text for text in folded):
        found.append("notes")
    return found


def test_level_1_sweep_of_the_20_orders_has_no_level_2_field_or_personal_data(
    lookup, sessions, data_copy_dir: Path, raw_orders: dict[int, Row], owners: dict[int, Owner]
) -> None:
    products = {row["product_id"]: row["name"] for row in read_rows(data_copy_dir, "products")}
    items = read_rows(data_copy_dir, "order_items")
    for order_id in ORDER_IDS:
        row = raw_orders[order_id]
        owner = owners[order_id]
        result = lookup.lookup(sessions.create_session(), order_id=order_id)
        # Only the kind of each problem is collected, so a failure never prints personal data.
        problems = []
        if (result.outcome, result.order_id) != (OrderOutcome.LEVEL_1, order_id):
            problems.append("outcome")
        expected = [("order_status", STATUS_LABELS[row["status"]], f"orders.csv:{order_id}")]
        if row["estimated_delivery"]:
            year, month, day = row["estimated_delivery"].split("-")
            expected.append(("date", f"{day}/{month}/{year}", f"orders.csv:{order_id}"))
        if [(fact.kind.value, fact.canonical, fact.source) for fact in result.facts] != expected:
            problems.append("facts")
        texts = result_texts(result)
        item_names = [products[i["product_id"]] for i in items if i["order_id"] == str(order_id)]
        problems += level_2_fields_found(texts, row, item_names)
        problems += contact_findings(texts, owner)
        if any(name_tokens(owner.full_name) & words(text) for text in texts):
            problems.append("name token")
        assert problems == [], f"order {order_id}: {problems} in the level 1 result"


def test_level_2_sweep_of_the_20_orders_has_only_the_first_name(
    lookup, sessions, raw_orders: dict[int, Row], owners: dict[int, Owner]
) -> None:
    for order_id in ORDER_IDS:
        row = raw_orders[order_id]
        owner = owners[order_id]
        result = lookup.lookup(sessions.create_session(), order_id=order_id, phone=owner.phone)
        # Only the kind of each problem is collected, so a failure never prints personal data.
        problems = []
        if (result.outcome, result.order_id) != (OrderOutcome.LEVEL_2, order_id):
            problems.append("outcome")
        first_name = fold(owner.full_name.split()[0])
        named = [fact for fact in result.facts if fact.label == FIRST_NAME_LABEL]
        if [fold(fact.canonical) for fact in named] != [first_name]:
            problems.append("first-name fact")
        others = [fact for fact in result.facts if fact.label != FIRST_NAME_LABEL]
        other_texts = [t for fact in others for t in (fact.canonical, fact.label, fact.source)]
        if any(first_name in words(text) for text in other_texts):
            problems.append("first name outside its fact")
        surname = name_tokens(owner.full_name) - {first_name}
        if any(surname & words(text) for text in result_texts(result)):
            problems.append("name token")
        problems += contact_findings(result_texts(result), owner)
        totals = [fact.canonical for fact in result.facts if fact.label == "total do pedido"]
        if totals != [brl(row["total_brl"])]:
            problems.append("total")
        tracking = [fact.canonical for fact in result.facts if fact.kind.value == "tracking"]
        tracked = row["status"] in ("shipped", "delivered")
        if tracking != ([row["tracking_code"]] if tracked else []):
            problems.append("tracking")
        assert problems == [], f"order {order_id}: {problems} in the level 2 result"


def test_state_keeps_only_the_customer_id(lookup, session_id: str, history_dir: Path) -> None:
    assert lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE).outcome is (
        OrderOutcome.LEVEL_2
    )
    state = raw_state(history_dir, session_id)
    assert set(state) == STATE_KEYS
    assert state["verified_customer_id"] == 2
    assert files_containing(history_dir, "99654") == []
    assert files_containing(history_dir, "Ana") == []


def test_phone_never_reaches_history_files_logs_or_results(
    lookup, session_id: str, history_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    results = [
        lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE),
        lookup.lookup(session_id, order_id=7, phone=CUSTOMER_2_PHONE),
        lookup.lookup(session_id, order_id=7, phone=CUSTOMER_14_PHONE),
    ]
    assert [result.outcome for result in results] == [
        OrderOutcome.LEVEL_2,
        OrderOutcome.WRONG_PHONE,
        OrderOutcome.LEVEL_2,
    ]
    # The wrong attempt was recorded, so the counter file exists and is part of the sweep.
    assert (history_dir / "order_attempts.json").exists()
    texts = [text for result in results for text in result_texts(result)]
    for digits in ("99654", "99789"):
        assert files_containing(history_dir, digits) == []
        assert digits not in caplog.text
        assert not any(digits in text for text in texts)
    state = raw_state(history_dir, session_id)
    assert set(state) == STATE_KEYS
    assert state["verified_customer_id"] == 14
