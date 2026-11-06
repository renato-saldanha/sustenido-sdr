"""Per-order wrong-attempt counter shared by every session (SVC-ORDER-ATTEMPTS-*)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path

import pytest

from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.errors import HistoryWriteError
from tests.unit.session.conftest import (
    NOW,
    NOW_ISO,
    QUARANTINE_STAMP,
    FailingWriter,
    read_raw,
    tree,
    write_raw,
)

TRUNCATED = '{"version": 1, "orders": {'


@pytest.fixture
def attempts(history_dir, clock) -> OrderAttemptStore:
    return OrderAttemptStore(history_dir, clock)


def test_attempts_shared_across_instances(history_dir, clock) -> None:
    first = OrderAttemptStore(history_dir, clock)
    second = OrderAttemptStore(history_dir, clock)
    first.record_wrong(7)
    first.record_wrong(7)
    second.record_wrong(7)
    for reader in (first, second):
        seven = reader.get(7)
        assert seven.wrong_attempts == 3
        assert seven.last_wrong_at == NOW
        assert seven.unreadable is False
        assert reader.get(8).wrong_attempts == 0
    assert read_raw(history_dir / "order_attempts.json") == {
        "version": 1,
        "orders": {"7": {"wrong_attempts": 3, "last_wrong_at": NOW_ISO}},
    }
    assert tree(history_dir) == ["order_attempts.json"]


def test_unknown_order_reports_zero_and_none(attempts, history_dir) -> None:
    result = attempts.get(8)
    assert (result.order_id, result.wrong_attempts) == (8, 0)
    assert result.last_wrong_at is None
    assert result.unreadable is False
    assert tree(history_dir) == []


def test_record_wrong_returns_the_stored_value(attempts) -> None:
    assert attempts.record_wrong(7).wrong_attempts == 1
    second = attempts.record_wrong(7)
    assert (second.wrong_attempts, second.last_wrong_at) == (2, NOW)


def test_concurrent_increments_all_counted(history_dir, clock) -> None:
    def worker() -> None:
        counter = OrderAttemptStore(history_dir, clock)
        for _ in range(25):
            counter.record_wrong(7)

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(60)
    assert OrderAttemptStore(history_dir, clock).get(7).wrong_attempts == 100
    assert read_raw(history_dir / "order_attempts.json")["orders"]["7"]["wrong_attempts"] == 100


def test_reset_only_that_order(attempts) -> None:
    for _ in range(3):
        attempts.record_wrong(7)
    attempts.record_wrong(8)
    attempts.reset(7)
    seven = attempts.get(7)
    assert (seven.wrong_attempts, seven.last_wrong_at) == (0, None)
    assert attempts.get(8).wrong_attempts == 1


def test_reset_of_unknown_order_writes_nothing(attempts, history_dir) -> None:
    attempts.reset(7)
    assert tree(history_dir) == []


@pytest.mark.parametrize("order_id", [0, -3])
def test_order_id_must_be_positive(attempts, order_id) -> None:
    for call in (attempts.get, attempts.record_wrong, attempts.reset):
        with pytest.raises(ValueError):
            call(order_id)


def test_corrupt_counter_flags_unreadable_and_quarantines(attempts, history_dir, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    first = attempts.get(7)
    assert first.unreadable is True
    assert first.wrong_attempts == 0
    quarantined = history_dir / f"order_attempts.json.broken-{QUARANTINE_STAMP}"
    assert quarantined.read_text(encoding="utf-8") == TRUNCATED
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert quarantined.name in warnings[0].getMessage()
    assert "orders" not in warnings[0].getMessage()
    second = attempts.get(7)
    assert (second.wrong_attempts, second.unreadable) == (0, False)


@pytest.mark.parametrize(
    "content",
    [
        {"version": 2, "orders": {}},
        {"version": 1, "orders": {"seven": {"wrong_attempts": 1, "last_wrong_at": NOW_ISO}}},
        {"version": 1, "orders": {"7": {"wrong_attempts": 0, "last_wrong_at": NOW_ISO}}},
        {"version": 1, "orders": {"7": {"wrong_attempts": 1, "last_wrong_at": "2026-10-31"}}},
        {"version": 1, "orders": {}, "extra": 1},
        {"version": 1, "orders": {"7": {"wrong_attempts": 1, "last_wrong_at": NOW_ISO, "x": 1}}},
        [],
    ],
)
def test_counter_out_of_schema_is_unreadable(attempts, history_dir, content) -> None:
    write_raw(history_dir / "order_attempts.json", content if isinstance(content, dict) else "[]")
    assert attempts.get(7).unreadable is True
    assert len(list(history_dir.glob("order_attempts.json.broken-*"))) == 1


def test_recording_on_a_corrupt_counter_restarts_and_flags_it(attempts, history_dir) -> None:
    write_raw(history_dir / "order_attempts.json", TRUNCATED)
    result = attempts.record_wrong(7)
    assert (result.wrong_attempts, result.unreadable) == (1, True)
    assert attempts.get(7).wrong_attempts == 1
    assert attempts.get(7).unreadable is False


def test_attempts_file_at_history_root(attempts, history_dir) -> None:
    attempts.record_wrong(7)
    assert (history_dir / "order_attempts.json").is_file()
    assert not (history_dir / "sessions").exists()


def test_failed_attempt_write_keeps_count(history_dir, clock) -> None:
    OrderAttemptStore(history_dir, clock).record_wrong(7)
    OrderAttemptStore(history_dir, clock).record_wrong(7)
    broken = OrderAttemptStore(history_dir, clock, writer=FailingWriter())
    with pytest.raises(HistoryWriteError) as raised:
        broken.record_wrong(7)
    assert raised.value.code == "HISTORY_WRITE_FAILED"
    after = broken.get(7)
    assert (after.wrong_attempts, after.unreadable) == (2, False)


def test_failed_reset_keeps_count(history_dir, clock) -> None:
    OrderAttemptStore(history_dir, clock).record_wrong(7)
    broken = OrderAttemptStore(history_dir, clock, writer=FailingWriter())
    with pytest.raises(HistoryWriteError):
        broken.reset(7)
    assert broken.get(7).wrong_attempts == 1


def test_file_is_not_the_directory_of_sessions(history_dir: Path, clock) -> None:
    OrderAttemptStore(history_dir, clock).record_wrong(7)
    assert tree(history_dir) == ["order_attempts.json"]
