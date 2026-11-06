"""Fail closed: one read of the counter per turn, unreadable files and failed reads and writes
(SVC-FAIL-CLOSED-*).

Red zone (Regra 9): an unreadable counter, a failed read and a failed write never release level 2
nor tell the result of a phone comparison; the outcome is `details_unavailable`, with only the
level 1 facts when there is an order.
"""

from __future__ import annotations

import errno
import logging
import re
from datetime import timedelta
from pathlib import Path

import pytest

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.orders import OrderLookup, OrderLookupResult, OrderOutcome
from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.errors import HistoryWriteError
from sustenido_sdr.session.store import SessionStore
from tests.unit.orders.conftest import (
    CUSTOMER_2_PHONE,
    CUSTOMER_14_PHONE,
    NOW_ISO,
    UNREGISTERED_PHONE,
    facts_by_label,
    kinds_of,
    level_1_view,
    raw_state,
    recorded_attempts,
)
from tests.unit.session.conftest import FailingWriter, write_raw

TRUNCATED = '{"version": 1, "orders": {'
ORDER_8_LEVEL_1 = [("order_status", "enviado"), ("date", "28/02/2026")]
SERVICE_LOGGER = "sustenido_sdr.orders.service"


def lookup_warnings(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == SERVICE_LOGGER and record.levelno == logging.WARNING
    ]


def broken_lookup(data_store, history_dir: Path, clock: FixedClock) -> OrderLookup:
    """Both F11 stores rebuilt over the same directory with the writer that always fails."""
    writer = FailingWriter()
    return OrderLookup(
        data_store,
        SessionStore(history_dir, clock, writer),
        OrderAttemptStore(history_dir, clock, writer),
        clock,
    )


def pending_and_counters(history_dir: Path, session_id: str) -> tuple:
    state = raw_state(history_dir, session_id)
    return (
        state["verified_customer_id"],
        state["pending_order_id"],
        state["wrong_phone_attempts"],
    )


def test_unreadable_counter_denies_level_2_in_that_turn(
    lookup, session_id: str, history_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    lookup.lookup(session_id, order_id=8)
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, 8)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert (result.attempts_left, result.block) == (None, None)
    assert pending_and_counters(history_dir, session_id) == (None, 8, 0)
    quarantined = history_dir / "order_attempts.json.broken-20261031T100000"
    assert quarantined.read_text(encoding="utf-8") == TRUNCATED
    # Nothing counted: the quarantined file is not replaced in this turn.
    assert not (history_dir / "order_attempts.json").exists()
    warnings = lookup_warnings(caplog)
    assert len(warnings) == 1
    assert "details_unavailable" in warnings[0]
    assert "order 8" in warnings[0]
    assert "99654" not in caplog.text


def test_unreadable_counter_denies_level_2_to_a_session_already_verified_as_the_owner(
    lookup, session_id: str, history_dir: Path
) -> None:
    verified = lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    assert verified.outcome is OrderOutcome.LEVEL_2
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    result = lookup.lookup(session_id, order_id=8)
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, 8)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert "name" not in kinds_of(result)
    # Only that turn is denied: the verification stays, and the restarted counter reads fine.
    assert lookup.lookup(session_id, order_id=8).outcome is OrderOutcome.LEVEL_2


def test_next_turn_after_unreadable_counter_uses_the_restarted_counter(
    lookup, session_id: str, history_dir: Path
) -> None:
    lookup.lookup(session_id, order_id=8)
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    result = lookup.lookup(session_id, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_2, 8)
    assert facts_by_label(result)["primeiro nome do cliente"] == ["Ana"]
    assert raw_state(history_dir, session_id)["verified_customer_id"] == 2
    quarantined = history_dir / "order_attempts.json.broken-20261031T100000"
    assert quarantined.read_text(encoding="utf-8") == TRUNCATED


class CountingAttempts:
    """The F11 counter, counting the reads (`get`), which is the behavior under test."""

    def __init__(self, inner: OrderAttemptStore) -> None:
        self._inner = inner
        self.reads = 0

    def get(self, order_id: int):
        self.reads += 1
        return self._inner.get(order_id)

    def record_wrong(self, order_id: int):
        return self._inner.record_wrong(order_id)


def test_counter_is_read_at_most_once_per_turn(
    data_store, sessions, attempts, clock: FixedClock, history_dir: Path
) -> None:
    counting = CountingAttempts(attempts)
    lookup = OrderLookup(data_store, sessions, counting, clock)
    s, other = sessions.create_session(), sessions.create_session()
    turns = [
        (s, {}, OrderOutcome.ASK_ORDER_ID),
        (s, {"order_id": 21}, OrderOutcome.NOT_FOUND),
        (s, {"order_id": 8}, OrderOutcome.LEVEL_1),
        (s, {"phone": CUSTOMER_2_PHONE}, OrderOutcome.LEVEL_2),
        (s, {"order_id": 8}, OrderOutcome.LEVEL_2),
        (s, {"order_id": 7, "phone": UNREGISTERED_PHONE}, OrderOutcome.WRONG_PHONE),
        (other, {"order_id": 7, "phone": UNREGISTERED_PHONE}, OrderOutcome.WRONG_PHONE),
        (other, {"order_id": 7, "phone": UNREGISTERED_PHONE}, OrderOutcome.BLOCKED),
        (s, {"order_id": 7, "phone": CUSTOMER_14_PHONE}, OrderOutcome.BLOCKED),
        (s, {"order_id": 9, "phone": UNREGISTERED_PHONE}, OrderOutcome.WRONG_PHONE),
        (s, {"order_id": 17, "phone": UNREGISTERED_PHONE}, OrderOutcome.BLOCKED),
        (s, {"order_id": 8, "phone": CUSTOMER_2_PHONE}, OrderOutcome.BLOCKED),
    ]
    reads = []
    for session, kwargs, expected in turns:
        before = counting.reads
        assert lookup.lookup(session, **kwargs).outcome is expected, f"turn {kwargs}"
        reads.append(counting.reads - before)
    unreadable_session = sessions.create_session()
    lookup.lookup(unreadable_session, order_id=8)
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    before = counting.reads
    denied = lookup.lookup(unreadable_session, phone=CUSTOMER_2_PHONE)
    assert denied.outcome is OrderOutcome.DETAILS_UNAVAILABLE
    reads.append(counting.reads - before)
    assert max(reads) == 1
    assert {expected for _, _, expected in turns} | {denied.outcome} == set(OrderOutcome)


def test_unreadable_state_is_not_verified(
    lookup, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    write_raw(history_dir / "sessions" / f"{session_id}.state.json", "isto não é json")
    clock.advance(timedelta(minutes=5))
    result = lookup.lookup(session_id, order_id=8)
    assert (result.outcome, result.order_id) == (OrderOutcome.LEVEL_1, 8)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    quarantined = history_dir / "sessions" / f"{session_id}.state.json.broken-20261031T100500"
    assert quarantined.read_text(encoding="utf-8") == "isto não é json"
    state = raw_state(history_dir, session_id)
    assert (state["verified_customer_id"], state["pending_order_id"]) == (None, 8)


def test_failed_verification_write_denies_level_2_and_keeps_disk_unverified(
    lookup, data_store, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    lookup.lookup(session_id, order_id=8)
    result = broken_lookup(data_store, history_dir, clock).lookup(
        session_id, phone=CUSTOMER_2_PHONE
    )
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, 8)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert "name" not in kinds_of(result)
    assert pending_and_counters(history_dir, session_id) == (None, 8, 0)
    assert recorded_attempts(history_dir) == {}


@pytest.mark.parametrize(
    ("state_fails", "counter_fails"),
    [(True, True), (False, True), (True, False)],
    ids=["both-stores", "counter-only", "state-only"],
)
def test_failed_wrong_attempt_write_ends_in_details_unavailable(
    lookup,
    data_store,
    session_id: str,
    history_dir: Path,
    clock: FixedClock,
    state_fails: bool,
    counter_fails: bool,
) -> None:
    lookup.lookup(session_id, order_id=8)
    writer = FailingWriter()
    broken = OrderLookup(
        data_store,
        SessionStore(history_dir, clock, writer if state_fails else None),
        OrderAttemptStore(history_dir, clock, writer if counter_fails else None),
        clock,
    )
    result = broken.lookup(session_id, phone=UNREGISTERED_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, 8)
    assert (result.attempts_left, result.block) == (None, None)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    # The counter is written first: with only the state failing, the attempt is already recorded.
    expected = {} if counter_fails else {"8": {"wrong_attempts": 1, "last_wrong_at": NOW_ISO}}
    assert recorded_attempts(history_dir) == expected


class CorruptedAfterRead:
    """The F11 counter whose file turns unreadable right after the turn's read, as if another
    process had broken it before the wrong attempt is recorded."""

    def __init__(self, inner: OrderAttemptStore, path: Path) -> None:
        self._inner = inner
        self._path = path

    def get(self, order_id: int):
        counter = self._inner.get(order_id)
        write_raw(self._path, TRUNCATED)
        return counter

    def record_wrong(self, order_id: int):
        return self._inner.record_wrong(order_id)


def test_record_wrong_finding_unreadable_counter_ends_in_details_unavailable(
    data_store, sessions, attempts, session_id: str, history_dir: Path, clock: FixedClock
) -> None:
    corrupted = CorruptedAfterRead(attempts, history_dir / "order_attempts.json")
    lookup = OrderLookup(data_store, sessions, corrupted, clock)
    result = lookup.lookup(session_id, order_id=8, phone=UNREGISTERED_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, 8)
    assert (result.attempts_left, result.block) == (None, None)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert (history_dir / "order_attempts.json.broken-20261031T100000").exists()


class FailingStateRead:
    """The F11 session store whose state read fails (the quarantine could not be done, or the
    file system refused the read)."""

    def __init__(self, inner: SessionStore, error: Exception) -> None:
        self._inner = inner
        self._error = error
        self.saves = 0

    def load_state(self, session_id: str):
        raise self._error

    def save_state(self, session_id: str, state):
        self.saves += 1
        return self._inner.save_state(session_id, state)


@pytest.mark.parametrize(
    "error",
    [HistoryWriteError(), PermissionError(errno.EACCES, "Permission denied")],
    ids=["history-write-error", "os-error"],
)
@pytest.mark.parametrize("order_id", [8, None], ids=["with-number", "phone-only"])
def test_state_read_failure_ends_in_details_unavailable(
    data_store,
    sessions,
    attempts,
    session_id: str,
    history_dir: Path,
    clock: FixedClock,
    error: Exception,
    order_id: int | None,
) -> None:
    before = raw_state(history_dir, session_id)
    failing = FailingStateRead(sessions, error)
    lookup = OrderLookup(data_store, failing, attempts, clock)
    result = lookup.lookup(session_id, order_id=order_id, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, order_id)
    assert level_1_view(result) == (ORDER_8_LEVEL_1 if order_id else [])
    assert (result.attempts_left, result.block, result.verification_expired) == (
        None,
        None,
        False,
    )
    assert failing.saves == 0
    assert raw_state(history_dir, session_id) == before
    assert not (history_dir / "order_attempts.json").exists()


class FailingCounterRead:
    """The F11 counter whose read fails (the quarantine could not be done, or the file system
    refused the read)."""

    def __init__(self, error: Exception) -> None:
        self._error = error

    def get(self, order_id: int):
        raise self._error

    def record_wrong(self, order_id: int):
        raise AssertionError("a failed read must not lead to recording an attempt")


@pytest.mark.parametrize(
    "error",
    [HistoryWriteError(), PermissionError(errno.EACCES, "Permission denied")],
    ids=["history-write-error", "os-error"],
)
def test_counter_read_failure_ends_in_details_unavailable(
    data_store, sessions, session_id: str, history_dir: Path, clock: FixedClock, error: Exception
) -> None:
    lookup = OrderLookup(data_store, sessions, FailingCounterRead(error), clock)
    result = lookup.lookup(session_id, order_id=8, phone=CUSTOMER_2_PHONE)
    assert (result.outcome, result.order_id) == (OrderOutcome.DETAILS_UNAVAILABLE, 8)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert pending_and_counters(history_dir, session_id) == (None, 8, 0)


def test_pending_write_failure_keeps_level_1_and_logs_warning(
    data_store, session_id: str, history_dir: Path, clock: FixedClock, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    result = broken_lookup(data_store, history_dir, clock).lookup(session_id, order_id=8)
    assert result == OrderLookupResult(outcome=OrderOutcome.LEVEL_1, order_id=8, facts=result.facts)
    assert level_1_view(result) == ORDER_8_LEVEL_1
    assert raw_state(history_dir, session_id)["pending_order_id"] is None
    warnings = lookup_warnings(caplog)
    assert len(warnings) == 1
    assert "level_1" in warnings[0]
    assert "order 8" in warnings[0]
    assert "HistoryWriteError" in warnings[0]


def test_failure_logs_carry_no_phone_name_or_customer_id(
    lookup, data_store, sessions, history_dir: Path, clock: FixedClock, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    # Unreadable counter with the owner's phone (order 8, customer 2).
    first = sessions.create_session()
    lookup.lookup(first, order_id=8)
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    lookup.lookup(first, phone=CUSTOMER_2_PHONE)
    # Failed verification write (order 7, customer 14) and failed wrong attempt (order 8).
    broken = broken_lookup(data_store, history_dir, clock)
    broken.lookup(sessions.create_session(), order_id=7, phone=CUSTOMER_14_PHONE)
    broken.lookup(sessions.create_session(), order_id=8, phone=UNREGISTERED_PHONE)
    records = [r for r in caplog.records if r.name == SERVICE_LOGGER]
    assert [r.levelno for r in records] == [logging.WARNING] * 3
    for record in records:
        message = record.getMessage()
        # The only number in a line is the order's: no customer_id and no phone digits.
        assert len(set(re.findall(r"\d+", message))) == 1, "a number besides the order's"
        assert re.search(r"\border [78]\b", message), "the order number"
        assert "customer" not in message.lower()
    # The whole log (F11's lines and the stacks included) has no phone and no first name.
    for digits in ("99654", "99789"):
        assert digits not in caplog.text
    for first_name in ("Ana", "Letícia"):
        assert not re.search(rf"\b{first_name}\b", caplog.text)
