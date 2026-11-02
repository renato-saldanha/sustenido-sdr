"""The order of the turn: ask for the number, "not found" and the public interface (SVC-IDENTIFY-*).

Red zone (Regra 11): there is no lookup by name, phone or e-mail, and a phone without an order in
the turn is neither compared, counted nor kept.
"""

from __future__ import annotations

import dataclasses
import inspect
from pathlib import Path

import pytest

import sustenido_sdr.orders as orders
from sustenido_sdr.orders import OrderLookup, OrderLookupResult, OrderOutcome
from sustenido_sdr.session.errors import InvalidSessionIdError, SessionNotFoundError
from tests.unit.orders.conftest import CUSTOMER_2_PHONE, raw_state, recorded_attempts
from tests.unit.session.conftest import tree

UNTOUCHED = (None, None, None, None, 0, False)


def untouched_state(history_dir: Path, session_id: str) -> tuple:
    state = raw_state(history_dir, session_id)
    return (
        state["verified_customer_id"],
        state["verified_at"],
        state["pending_order_id"],
        state["pending_order_at"],
        state["wrong_phone_attempts"],
        state["verification_blocked"],
    )


def test_no_order_number_asks_for_it(lookup, session_id: str, history_dir: Path) -> None:
    result = lookup.lookup(session_id)
    assert result == OrderLookupResult(outcome=OrderOutcome.ASK_ORDER_ID)
    assert untouched_state(history_dir, session_id) == UNTOUCHED
    assert not (history_dir / "order_attempts.json").exists()


def test_phone_without_order_context_asks_for_the_number_and_is_not_counted(
    lookup, session_id: str, history_dir: Path
) -> None:
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert result == OrderLookupResult(outcome=OrderOutcome.ASK_ORDER_ID)
    assert untouched_state(history_dir, session_id) == UNTOUCHED
    assert not (history_dir / "order_attempts.json").exists()


@pytest.mark.parametrize("phone", [None, CUSTOMER_2_PHONE])
def test_unknown_order_is_not_found_without_counting(
    lookup, session_id: str, history_dir: Path, phone: str | None
) -> None:
    result = lookup.lookup(session_id, order_id=21, phone=phone)
    assert result == OrderLookupResult(outcome=OrderOutcome.NOT_FOUND, order_id=21)
    assert untouched_state(history_dir, session_id) == UNTOUCHED
    assert recorded_attempts(history_dir) == {}


def test_not_found_clears_the_pending_order(lookup, session_id: str, history_dir: Path) -> None:
    lookup.lookup(session_id, order_id=8)
    assert raw_state(history_dir, session_id)["pending_order_id"] == 8
    result = lookup.lookup(session_id, order_id=21)
    assert (result.outcome, result.order_id) == (OrderOutcome.NOT_FOUND, 21)
    state = raw_state(history_dir, session_id)
    assert (state["pending_order_id"], state["pending_order_at"]) == (None, None)


def test_lookup_interface_has_no_name_email_or_text_parameter() -> None:
    public = {name: getattr(orders, name) for name in orders.__all__}
    classes = {name for name, value in public.items() if inspect.isclass(value)}
    assert classes == {"BlockScope", "OrderLookup", "OrderLookupResult", "OrderOutcome"}
    # No public function at all: nothing lists orders or customers (Regra 11).
    assert [name for name, value in public.items() if inspect.isfunction(value)] == []
    methods = [
        name
        for name, _ in inspect.getmembers(OrderLookup, inspect.isfunction)
        if not name.startswith("_")
    ]
    assert methods == ["lookup"]
    assert list(inspect.signature(OrderLookup.lookup).parameters) == [
        "self",
        "session_id",
        "order_id",
        "phone",
    ]
    fields = [field.name for field in dataclasses.fields(OrderLookupResult)]
    assert fields == [
        "outcome",
        "order_id",
        "facts",
        "attempts_left",
        "block",
        "verification_expired",
    ]
    banned = ("phone", "customer", "owner", "name", "email", "text", "message")
    assert not [field for field in fields if any(word in field for word in banned)]


def test_session_errors_propagate(lookup, history_dir: Path) -> None:
    with pytest.raises(InvalidSessionIdError):
        lookup.lookup("not a session!", order_id=8)
    # Well formed and with the shape of an issued ID, but never issued.
    with pytest.raises(SessionNotFoundError):
        lookup.lookup("k3f9a2x7qm", order_id=8, phone=CUSTOMER_2_PHONE)
    assert tree(history_dir) == []
