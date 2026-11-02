"""Phone verification: it covers the owner (not only the order) and lasts 30 minutes from the last
confirmation (SVC-DETAILS-01, SVC-DETAILS-05, SVC-VERIFY-*, SVC-EXPIRY-*).

Red zone (Regras 8 and 9): level 2 needs the owner's phone or a session verified as the owner;
the verification is written before level 2 is released, and only the `customer_id` is kept.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.orders import OrderLookup, OrderLookupResult, OrderOutcome
from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.store import SessionStore
from tests.unit.orders.conftest import (
    CUSTOMER_2_PHONE,
    CUSTOMER_14_PHONE,
    NOW,
    NOW_ISO,
    UNREGISTERED_PHONE,
    Owner,
    facts_by_label,
    kinds_of,
    level_1_view,
    raw_state,
    recorded_attempts,
)

ORDER_7_LEVEL_1 = [("order_status", "entregue"), ("date", "17/02/2026")]
ORDER_8_LEVEL_1 = [("order_status", "enviado"), ("date", "28/02/2026")]
ORDER_8_LEVEL_2 = [
    ("order_status", "enviado", "status do pedido", "orders.csv:8"),
    ("date", "28/02/2026", "previsão de entrega", "orders.csv:8"),
    ("name", "Kala KA-C Concert Mogno × 1", "item do pedido", "order_items.csv:8"),
    ("price", "R$ 349,90", "total do pedido", "orders.csv:8"),
    ("name", "débito", "forma de pagamento", "orders.csv:8"),
    ("tracking", "BRJL5544332BR", "código de rastreio", "orders.csv:8"),
    (
        "policy",
        "O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog.",
        "onde acompanhar o rastreio",
        "manual §5.3",
    ),
    ("name", "Ana", "primeiro nome do cliente", "customers.csv:2"),
]


def verification_of(history_dir: Path, session_id: str) -> tuple:
    state = raw_state(history_dir, session_id)
    return state["verified_customer_id"], state["verified_at"]


@pytest.mark.parametrize("phone", [CUSTOMER_2_PHONE, "67996547821"])
def test_owner_phone_verifies_in_formatted_and_digits_forms(
    lookup, session_id: str, history_dir: Path, phone: str
) -> None:
    result = lookup.lookup(session_id, order_id=8, phone=phone)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 8)
    assert [(f.kind.value, f.canonical, f.label, f.source) for f in result.facts] == (
        ORDER_8_LEVEL_2
    )
    assert (result.attempts_left, result.block, result.verification_expired) == (
        None,
        None,
        False,
    )
    state = raw_state(history_dir, session_id)
    assert verification_of(history_dir, session_id) == (2, NOW_ISO)
    assert (state["pending_order_id"], state["pending_order_at"]) == (None, None)
    assert not [key for key in state if "phone" in key and key != "wrong_phone_attempts"]


def test_other_customer_phone_is_a_wrong_attempt(
    lookup, session_id: str, history_dir: Path
) -> None:
    # Order 7 belongs to customer 14; the phone is customer 2's.
    lookup.lookup(session_id, order_id=7)
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id, result.attempts_left) == (
        OrderOutcome.WRONG_PHONE,
        7,
        2,
    )
    assert level_1_view(result) == ORDER_7_LEVEL_1
    state = raw_state(history_dir, session_id)
    assert (
        state["wrong_phone_attempts"],
        state["verified_customer_id"],
        state["pending_order_id"],
    ) == (1, None, 7)
    assert recorded_attempts(history_dir) == {"7": {"wrong_attempts": 1, "last_wrong_at": NOW_ISO}}


def test_wrong_phone_result_does_not_reveal_whose_phone_it_is(
    lookup, data_store, session_id: str, tmp_path: Path
) -> None:
    lookup.lookup(session_id, order_id=7)
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    # The same steps in another empty history, with a phone that belongs to no customer.
    other_history = tmp_path / "reference-history"
    other_history.mkdir()
    other_clock = FixedClock(NOW)
    other_sessions = SessionStore(other_history, other_clock)
    reference_lookup = OrderLookup(
        data_store, other_sessions, OrderAttemptStore(other_history, other_clock), other_clock
    )
    reference_session = other_sessions.create_session()
    reference_lookup.lookup(reference_session, order_id=7)
    reference = reference_lookup.lookup(reference_session, phone=UNREGISTERED_PHONE)
    assert result == reference


def test_verification_covers_the_customer_not_only_the_order(
    lookup, session_id: str, history_dir: Path, clock: FixedClock, owners: dict[int, Owner]
) -> None:
    # Customer 7 owns orders 2 and 20; the phone is read from the CSV, never written here.
    verified = lookup.lookup(session_id, order_id=2, phone=owners[2].phone)
    assert verified.outcome is OrderOutcome.LEVEL_2
    clock.advance(timedelta(minutes=5))
    result = lookup.lookup(session_id, order_id=20)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 20)
    labels = facts_by_label(result)
    assert (labels["total do pedido"], labels["primeiro nome do cliente"]) == (
        ["R$ 1.400,00"],
        ["Thiago"],
    )
    assert verification_of(history_dir, session_id) == (7, NOW_ISO)
    assert raw_state(history_dir, session_id)["wrong_phone_attempts"] == 0


def test_verified_customer_gets_level_1_for_another_customers_order(
    lookup, sessions, session_id: str, history_dir: Path
) -> None:
    assert lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE).outcome is (
        OrderOutcome.LEVEL_2
    )
    reference = lookup.lookup(sessions.create_session(), order_id=7)
    result = lookup.lookup(session_id, order_id=7)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_1, 7)
    assert level_1_view(result) == [("order_status", "entregue"), ("date", "17/02/2026")]
    assert "name" not in kinds_of(result)
    assert result == reference
    state = raw_state(history_dir, session_id)
    assert (state["verified_customer_id"], state["pending_order_id"]) == (2, 7)


def test_phone_ignored_when_session_already_verified_as_owner(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    clock.advance(timedelta(minutes=5))
    result = lookup.lookup(session_id, order_id=8, phone=UNREGISTERED_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 8)
    assert verification_of(history_dir, session_id) == (2, NOW_ISO)
    assert raw_state(history_dir, session_id)["wrong_phone_attempts"] == 0
    assert recorded_attempts(history_dir) == {}


def test_verification_valid_until_just_before_thirty_minutes(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    clock.advance(timedelta(minutes=29, seconds=59))
    result = lookup.lookup(session_id, order_id=8)
    assert result.outcome is OrderOutcome.LEVEL_2
    assert facts_by_label(result)["primeiro nome do cliente"] == ["Ana"]
    assert result.verification_expired is False
    assert verification_of(history_dir, session_id) == (2, NOW_ISO)


def test_verification_expires_at_thirty_minutes_with_indicator(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    clock.advance(timedelta(minutes=30))
    result = lookup.lookup(session_id, order_id=8)
    assert result == OrderLookupResult(
        outcome=OrderOutcome.LEVEL_1,
        order_id=8,
        facts=result.facts,
        verification_expired=True,
    )
    assert level_1_view(result) == ORDER_8_LEVEL_1
    state = raw_state(history_dir, session_id)
    assert verification_of(history_dir, session_id) == (None, None)
    assert (state["pending_order_id"], state["pending_order_at"]) == (
        8,
        "2026-10-31T10:30:00-04:00",
    )
    assert state["wrong_phone_attempts"] == 0
    assert recorded_attempts(history_dir) == {}


def test_level_2_without_phone_does_not_extend_the_verification(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    clock.advance(timedelta(minutes=20))
    assert lookup.lookup(session_id, order_id=8).outcome is OrderOutcome.LEVEL_2
    assert verification_of(history_dir, session_id) == (2, NOW_ISO)
    clock.advance(timedelta(minutes=10))
    expired = lookup.lookup(session_id, order_id=8)
    assert (expired.outcome, expired.verification_expired) == (OrderOutcome.LEVEL_1, True)


def test_clock_moved_back_invalidates_verification_and_pending_order(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    # Verified as customer 2 at 10:00, then order 7 pending at 10:00.
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    lookup.lookup(session_id, order_id=7)
    # Another REFERENCE_DATE puts the clock before both instants.
    clock.advance(timedelta(hours=-1))
    result = lookup.lookup(session_id)
    assert result == OrderLookupResult(outcome=OrderOutcome.ASK_ORDER_ID, verification_expired=True)
    assert verification_of(history_dir, session_id) == (None, None)
    state = raw_state(history_dir, session_id)
    assert (state["pending_order_id"], state["pending_order_at"]) == (None, None)
    assert lookup.lookup(session_id, order_id=8).outcome is OrderOutcome.LEVEL_1


class StoreWithoutOwners:
    """The F02 store for data where no order has an owner: there is nobody to compare a phone
    with, so comparing one at all would be the bug."""

    def __init__(self, inner) -> None:
        self._inner = inner

    def get_order(self, order_id: int):
        return self._inner.get_order(order_id)

    def order_owner(self, order_id: int) -> None:
        return None

    def phone_matches(self, customer_id: int, phone: str) -> bool:
        raise AssertionError("there is no owner to compare the phone with")


def test_order_without_owner_never_reaches_level_2_and_counts_wrong_phones(
    data_store, sessions, attempts, clock: FixedClock, history_dir: Path
) -> None:
    lookup = OrderLookup(StoreWithoutOwners(data_store), sessions, attempts, clock)
    session_id = sessions.create_session()
    lookup.lookup(session_id, order_id=8)
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id, result.attempts_left) == (
        OrderOutcome.WRONG_PHONE,
        8,
        2,
    )
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert raw_state(history_dir, session_id)["wrong_phone_attempts"] == 1
    assert recorded_attempts(history_dir) == {"8": {"wrong_attempts": 1, "last_wrong_at": NOW_ISO}}
    assert verification_of(history_dir, session_id) == (None, None)


def test_new_verification_replaces_the_previous_customer(
    lookup, session_id: str, history_dir: Path
) -> None:
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    result = lookup.lookup(session_id, order_id=7, phone=CUSTOMER_14_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 7)
    assert facts_by_label(result)["primeiro nome do cliente"] == ["Letícia"]
    assert verification_of(history_dir, session_id) == (14, NOW_ISO)
    # Level 2 leaves nothing pending.
    assert raw_state(history_dir, session_id)["pending_order_id"] is None
