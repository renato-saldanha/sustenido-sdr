"""Wrong phones, attempts left and the blocks of the session and of the order (SVC-BLOCK-*).

Red zone (Regra 9): 3 wrong phones in a session block the verification for the rest of it; 3
wrong phones for an order, in any session, block its level 2 for 30 minutes after the last one,
also for a session already verified as the owner. During a block, a phone is neither compared
nor counted.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.orders import BlockScope, OrderLookup, OrderLookupResult, OrderOutcome
from tests.unit.orders.conftest import (
    CUSTOMER_2_PHONE,
    CUSTOMER_14_PHONE,
    NOW_ISO,
    UNREGISTERED_PHONE,
    Owner,
    facts_by_label,
    kinds_of,
    level_1_view,
    raw_state,
    recorded_attempts,
)
from tests.unit.session.conftest import write_raw

ORDER_7_LEVEL_1 = [("order_status", "entregue"), ("date", "17/02/2026")]
ORDER_8_LEVEL_1 = [("order_status", "enviado"), ("date", "28/02/2026")]


def block_session(lookup: OrderLookup, session_id: str) -> list[OrderLookupResult]:
    """Orders 7, 9 and 17 with customer 2's phone, which is the phone of none of them."""
    return [lookup.lookup(session_id, order_id=n, phone=CUSTOMER_2_PHONE) for n in (7, 9, 17)]


def block_order_7(lookup: OrderLookup, sessions) -> list[OrderLookupResult]:
    """Sessions A, B and C, new, each with one wrong phone for order 7 (SVC-BLOCK-03)."""
    phones = (CUSTOMER_2_PHONE, UNREGISTERED_PHONE, CUSTOMER_2_PHONE)
    return [lookup.lookup(sessions.create_session(), order_id=7, phone=p) for p in phones]


def session_counters(history_dir: Path, session_id: str) -> tuple:
    state = raw_state(history_dir, session_id)
    return (
        state["verification_blocked"],
        state["wrong_phone_attempts"],
        state["verified_customer_id"],
    )


def wrong_attempts(history_dir: Path) -> dict[str, int]:
    return {key: value["wrong_attempts"] for key, value in recorded_attempts(history_dir).items()}


def test_attempts_left_decrease_with_each_wrong_phone(
    lookup, session_id: str, history_dir: Path
) -> None:
    first = lookup.lookup(session_id, order_id=7, phone=CUSTOMER_2_PHONE)
    assert (first.outcome, first.order_id, first.attempts_left) == (
        OrderOutcome.WRONG_PHONE,
        7,
        2,
    )
    assert level_1_view(first) == ORDER_7_LEVEL_1
    second = lookup.lookup(session_id, order_id=7, phone=UNREGISTERED_PHONE)
    assert (second.outcome, second.attempts_left, second.block) == (
        OrderOutcome.WRONG_PHONE,
        1,
        None,
    )
    assert session_counters(history_dir, session_id) == (False, 2, None)
    assert wrong_attempts(history_dir) == {"7": 2}


def test_third_wrong_phone_in_session_blocks_and_correct_phone_stays_blocked(
    lookup, session_id: str, history_dir: Path
) -> None:
    results = block_session(lookup, session_id)
    assert [(r.outcome, r.order_id, r.attempts_left, r.block) for r in results] == [
        (OrderOutcome.WRONG_PHONE, 7, 2, None),
        (OrderOutcome.WRONG_PHONE, 9, 1, None),
        (OrderOutcome.BLOCKED, 17, None, BlockScope.SESSION),
    ]
    assert level_1_view(results[2]) == [("order_status", "cancelado")]
    # The registered phone of customer 14, the owner of order 7.
    fourth = lookup.lookup(session_id, order_id=7, phone=CUSTOMER_14_PHONE)
    assert (fourth.outcome, fourth.order_id, fourth.block) == (
        OrderOutcome.BLOCKED,
        7,
        BlockScope.SESSION,
    )
    assert level_1_view(fourth) == ORDER_7_LEVEL_1
    assert "name" not in kinds_of(fourth)
    assert session_counters(history_dir, session_id) == (True, 3, None)
    assert wrong_attempts(history_dir) == {"7": 1, "9": 1, "17": 1}


def test_session_block_covers_other_orders_without_counting(
    lookup, session_id: str, history_dir: Path
) -> None:
    block_session(lookup, session_id)
    result = lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id, result.block) == (
        OrderOutcome.BLOCKED,
        8,
        BlockScope.SESSION,
    )
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert session_counters(history_dir, session_id) == (True, 3, None)
    assert "8" not in recorded_attempts(history_dir)


def test_session_block_clears_existing_verification(
    lookup, session_id: str, history_dir: Path
) -> None:
    assert lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE).outcome is (
        OrderOutcome.LEVEL_2
    )
    block_session(lookup, session_id)
    state = raw_state(history_dir, session_id)
    assert (state["verification_blocked"], state["verified_customer_id"], state["verified_at"]) == (
        True,
        None,
        None,
    )
    result = lookup.lookup(session_id, order_id=8)
    assert (result.outcome, result.block) == (OrderOutcome.BLOCKED, BlockScope.SESSION)
    assert "name" not in kinds_of(result)


def test_blocked_session_without_order_context_repeats_the_block(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    block_session(lookup, session_id)
    # The pending order 17 expires: the phone below comes with no order in the turn.
    clock.advance(timedelta(minutes=10))
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert result == OrderLookupResult(outcome=OrderOutcome.BLOCKED, block=BlockScope.SESSION)
    assert session_counters(history_dir, session_id) == (True, 3, None)
    assert wrong_attempts(history_dir) == {"7": 1, "9": 1, "17": 1}


def test_incoherent_counter_counts_as_blocked_session(
    lookup, session_id: str, history_dir: Path
) -> None:
    # 3 wrong phones without the block flag, as a hand-edited file could have.
    path = history_dir / "sessions" / f"{session_id}.state.json"
    write_raw(path, {**raw_state(history_dir, session_id), "wrong_phone_attempts": 3})
    result = lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.block) == (OrderOutcome.BLOCKED, BlockScope.SESSION)
    assert raw_state(history_dir, session_id)["verified_customer_id"] is None
    assert recorded_attempts(history_dir) == {}


def test_three_wrong_phones_across_sessions_block_the_order(
    lookup, sessions, history_dir: Path, clock: FixedClock
) -> None:
    results = block_order_7(lookup, sessions)
    assert [(r.outcome, r.attempts_left, r.block) for r in results] == [
        (OrderOutcome.WRONG_PHONE, 2, None),
        (OrderOutcome.WRONG_PHONE, 1, None),
        (OrderOutcome.BLOCKED, None, BlockScope.ORDER),
    ]
    session_d = sessions.create_session()
    clock.advance(timedelta(minutes=29, seconds=59))
    late = lookup.lookup(session_d, order_id=7, phone=CUSTOMER_14_PHONE)
    assert (late.outcome, late.order_id, late.block) == (
        OrderOutcome.BLOCKED,
        7,
        BlockScope.ORDER,
    )
    assert level_1_view(late) == ORDER_7_LEVEL_1
    assert "name" not in kinds_of(late)
    assert recorded_attempts(history_dir) == {"7": {"wrong_attempts": 3, "last_wrong_at": NOW_ISO}}
    assert session_counters(history_dir, session_d) == (False, 0, None)


def test_order_block_applies_to_verified_owner(lookup, sessions, history_dir: Path) -> None:
    owner_session = sessions.create_session()
    verified = lookup.lookup(owner_session, order_id=7, phone=CUSTOMER_14_PHONE)
    assert verified.outcome is OrderOutcome.LEVEL_2
    block_order_7(lookup, sessions)
    result = lookup.lookup(owner_session, order_id=7)
    assert (result.outcome, result.order_id, result.block) == (
        OrderOutcome.BLOCKED,
        7,
        BlockScope.ORDER,
    )
    assert level_1_view(result) == ORDER_7_LEVEL_1


def test_order_block_ends_at_thirty_minutes_without_resetting_the_counter(
    lookup, sessions, history_dir: Path, clock: FixedClock
) -> None:
    block_order_7(lookup, sessions)
    session_d = sessions.create_session()
    clock.advance(timedelta(minutes=30))
    result = lookup.lookup(session_d, order_id=7, phone=CUSTOMER_14_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 7)
    labels = facts_by_label(result)
    assert (
        labels["primeiro nome do cliente"],
        labels["total do pedido"],
        labels["código de rastreio"],
    ) == (["Letícia"], ["R$ 159,90"], ["BRKR1122334BR"])
    state = raw_state(history_dir, session_d)
    assert (state["verified_customer_id"], state["verified_at"]) == (
        14,
        "2026-10-31T10:30:00-04:00",
    )
    assert wrong_attempts(history_dir) == {"7": 3}


def test_wrong_phone_after_expired_order_block_blocks_again(
    lookup, sessions, history_dir: Path, clock: FixedClock
) -> None:
    block_order_7(lookup, sessions)
    session_d = sessions.create_session()
    clock.advance(timedelta(minutes=30))
    result = lookup.lookup(session_d, order_id=7, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.block) == (OrderOutcome.BLOCKED, BlockScope.ORDER)
    assert recorded_attempts(history_dir) == {
        "7": {"wrong_attempts": 4, "last_wrong_at": "2026-10-31T10:30:00-04:00"}
    }
    assert session_counters(history_dir, session_d) == (False, 1, None)


def test_block_scope_is_session_when_both_reach_the_limit(
    lookup, sessions, session_id: str, history_dir: Path
) -> None:
    for _ in range(2):
        lookup.lookup(sessions.create_session(), order_id=7, phone=CUSTOMER_2_PHONE)
    for order_id in (9, 17):
        lookup.lookup(session_id, order_id=order_id, phone=CUSTOMER_2_PHONE)
    # The 3rd wrong phone of the session is also the 3rd of order 7.
    result = lookup.lookup(session_id, order_id=7, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.block) == (OrderOutcome.BLOCKED, BlockScope.SESSION)
    assert wrong_attempts(history_dir)["7"] == 3
    assert session_counters(history_dir, session_id) == (True, 3, None)


class PhoneComparisonCounter:
    """The F02 store, counting the phone comparisons (the behavior under test)."""

    def __init__(self, inner) -> None:
        self._inner = inner
        self.comparisons = 0

    def get_order(self, order_id: int):
        return self._inner.get_order(order_id)

    def order_owner(self, order_id: int):
        return self._inner.order_owner(order_id)

    def phone_matches(self, customer_id: int, phone: str) -> bool:
        self.comparisons += 1
        return self._inner.phone_matches(customer_id, phone)


def test_phone_during_block_is_not_compared_nor_counted(
    data_store, sessions, attempts, clock: FixedClock, history_dir: Path, owners: dict[int, Owner]
) -> None:
    counting = PhoneComparisonCounter(data_store)
    lookup = OrderLookup(counting, sessions, attempts, clock)
    blocked_session = sessions.create_session()
    block_session(lookup, blocked_session)
    assert counting.comparisons == 3
    for order_id, phone in ((8, CUSTOMER_2_PHONE), (7, CUSTOMER_14_PHONE)):
        result = lookup.lookup(blocked_session, order_id=order_id, phone=phone)
        assert (result.outcome, result.block) == (OrderOutcome.BLOCKED, BlockScope.SESSION)
    assert counting.comparisons == 3
    # Order 20 (customer 7) blocked by three sessions; then its owner's phone, read from the CSV.
    for _ in range(3):
        lookup.lookup(sessions.create_session(), order_id=20, phone=UNREGISTERED_PHONE)
    assert counting.comparisons == 6
    late_session = sessions.create_session()
    late = lookup.lookup(late_session, order_id=20, phone=owners[20].phone)
    assert (late.outcome, late.block) == (OrderOutcome.BLOCKED, BlockScope.ORDER)
    assert counting.comparisons == 6
    assert wrong_attempts(history_dir) == {"7": 1, "9": 1, "17": 1, "20": 3}
    assert session_counters(history_dir, late_session) == (False, 0, None)
