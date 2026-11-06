"""Two-turn flow: the order being looked up and its 10-minute validity (SVC-TWO-TURN-*).

The customer may send the phone alone in the next turn: it is checked against the owner of the
order consulted before, if that was less than 10 minutes ago.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.orders import OrderLookupResult, OrderOutcome
from tests.unit.orders.conftest import (
    CUSTOMER_2_PHONE,
    NOW_ISO,
    facts_by_label,
    level_1_view,
    raw_state,
    recorded_attempts,
)

ORDER_8_LEVEL_1 = [("order_status", "enviado"), ("date", "28/02/2026")]


def verification_and_pending(history_dir: Path, session_id: str) -> tuple:
    state = raw_state(history_dir, session_id)
    return (
        state["verified_customer_id"],
        state["verified_at"],
        state["pending_order_id"],
        state["pending_order_at"],
    )


def test_phone_alone_after_order_lookup_unlocks_level_2(
    lookup, session_id: str, history_dir: Path
) -> None:
    first = lookup.lookup(session_id, order_id=8)
    assert (first.outcome, first.order_id) == (OrderOutcome.LEVEL_1, 8)
    second = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (second.outcome, second.order_id) == (OrderOutcome.LEVEL_2, 8)
    assert facts_by_label(second)["primeiro nome do cliente"] == ["Ana"]
    assert verification_and_pending(history_dir, session_id) == (2, NOW_ISO, None, None)


def test_number_then_phone_after_asking_for_the_number(
    lookup, session_id: str, history_dir: Path
) -> None:
    asked = lookup.lookup(session_id)
    assert asked == OrderLookupResult(outcome=OrderOutcome.ASK_ORDER_ID)
    number = lookup.lookup(session_id, order_id=8)
    assert (number.outcome, number.order_id) == (OrderOutcome.LEVEL_1, 8)
    assert level_1_view(number) == ORDER_8_LEVEL_1
    phone = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (phone.outcome, phone.order_id) == (OrderOutcome.LEVEL_2, 8)
    labels = facts_by_label(phone)
    assert (labels["primeiro nome do cliente"], labels["total do pedido"]) == (
        ["Ana"],
        ["R$ 349,90"],
    )
    assert raw_state(history_dir, session_id)["wrong_phone_attempts"] == 0
    assert recorded_attempts(history_dir) == {}


def test_pending_order_valid_until_just_before_ten_minutes(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8)
    clock.advance(timedelta(minutes=9, seconds=59))
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 8)
    labels = facts_by_label(result)
    assert (labels["primeiro nome do cliente"], labels["total do pedido"]) == (
        ["Ana"],
        ["R$ 349,90"],
    )
    assert verification_and_pending(history_dir, session_id) == (
        2,
        "2026-10-31T10:09:59-04:00",
        None,
        None,
    )
    assert raw_state(history_dir, session_id)["wrong_phone_attempts"] == 0
    assert recorded_attempts(history_dir) == {}


def test_pending_order_expires_at_ten_minutes(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8)
    clock.advance(timedelta(minutes=10))
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert result == OrderLookupResult(outcome=OrderOutcome.ASK_ORDER_ID)
    assert verification_and_pending(history_dir, session_id) == (None, None, None, None)
    assert raw_state(history_dir, session_id)["wrong_phone_attempts"] == 0
    assert recorded_attempts(history_dir) == {}


def test_explicit_number_replaces_the_pending_order(
    lookup, session_id: str, history_dir: Path
) -> None:
    lookup.lookup(session_id, order_id=8)
    result = lookup.lookup(session_id, order_id=7)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_1, 7)
    assert level_1_view(result) == [("order_status", "entregue"), ("date", "17/02/2026")]
    assert verification_and_pending(history_dir, session_id) == (None, None, 7, NOW_ISO)


def test_pending_order_refreshed_on_each_level_1(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    first = lookup.lookup(session_id, order_id=8)
    assert (first.outcome, first.order_id) == (OrderOutcome.LEVEL_1, 8)
    assert level_1_view(first) == ORDER_8_LEVEL_1
    assert verification_and_pending(history_dir, session_id) == (None, None, 8, NOW_ISO)
    clock.advance(timedelta(minutes=5))
    lookup.lookup(session_id, order_id=8)
    assert verification_and_pending(history_dir, session_id) == (
        None,
        None,
        8,
        "2026-10-31T10:05:00-04:00",
    )
