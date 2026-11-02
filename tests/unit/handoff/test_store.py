"""Handoff file: lock, atomic write, recovery from a corrupted file, concurrency, git ignore."""

from __future__ import annotations

import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest
from filelock import FileLock

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.handoff.models import HandoffRecord
from sustenido_sdr.handoff.store import HandoffStore, HandoffStoreError
from tests.unit.handoff.conftest import (
    START,
    dump_line,
    make_line,
    read_handoffs,
    seed_handoffs,
)

ROOT = Path(__file__).resolve().parents[3]


def _record(sequence: int = 1, **overrides: object) -> HandoffRecord:
    line = make_line(protocol=f"ENC-20260220-{sequence:04d}", **overrides)  # type: ignore[arg-type]
    return HandoffRecord.model_validate(line)


def _append(store: HandoffStore, record: HandoffRecord) -> None:
    with store.transaction() as transaction:
        transaction.commit([*transaction.records, record])


@pytest.fixture
def store(history_dir: Path, clock: FixedClock) -> HandoffStore:
    return HandoffStore(history_dir, clock)


def test_creates_history_dir_and_writes_one_json_line_per_record(
    store: HandoffStore, history_dir: Path
) -> None:
    assert not history_dir.exists()
    for sequence in (1, 2, 3):
        _append(store, _record(sequence))
    raw = (history_dir / "handoffs.jsonl").read_bytes().decode("utf-8")
    assert raw.endswith("\n")
    lines = raw.split("\n")[:-1]
    assert len(lines) == 3
    assert [line.startswith("{") and line.endswith("}") for line in lines] == [True] * 3
    assert [row["protocol"] for row in read_handoffs(history_dir)] == [
        "ENC-20260220-0001",
        "ENC-20260220-0002",
        "ENC-20260220-0003",
    ]


def test_write_is_atomic_and_leaves_no_temp_file(store: HandoffStore, history_dir: Path) -> None:
    _append(store, _record(summary="Pedido 8 atrasou e ninguém avisou."))
    assert list(history_dir.glob("*.tmp")) == []
    raw = (history_dir / "handoffs.jsonl").read_bytes().decode("utf-8")
    assert "ninguém" in raw
    assert "\\u" not in raw


def test_lines_use_the_key_order_of_the_spec(store: HandoffStore, history_dir: Path) -> None:
    _append(store, _record())
    raw = (history_dir / "handoffs.jsonl").read_bytes().decode("utf-8")
    assert raw == dump_line(make_line()) + "\n"


def test_failed_replace_keeps_previous_file(history_dir: Path, clock: FixedClock) -> None:
    before = seed_handoffs(history_dir, [make_line()])

    def failing_replace(source: Path, destination: Path) -> None:
        raise PermissionError("the file is open in another program")

    store = HandoffStore(history_dir, clock, replace_file=failing_replace)
    with pytest.raises(HandoffStoreError):
        _append(store, _record(2))
    assert (history_dir / "handoffs.jsonl").read_bytes() == before
    assert list(history_dir.glob("*.tmp")) == []


def test_lock_timeout_is_a_write_failure(history_dir: Path, clock: FixedClock) -> None:
    before = seed_handoffs(history_dir, [make_line()])
    store = HandoffStore(history_dir, clock, lock_timeout_seconds=0.2)
    started = time.monotonic()
    with FileLock(str(history_dir / "handoffs.jsonl.lock")), pytest.raises(HandoffStoreError):
        _append(store, _record(2))
    assert time.monotonic() - started < 2
    assert (history_dir / "handoffs.jsonl").read_bytes() == before


def test_lock_is_released_after_the_transaction(history_dir: Path, clock: FixedClock) -> None:
    store = HandoffStore(history_dir, clock, lock_timeout_seconds=0.2)
    _append(store, _record(1))
    _append(store, _record(2))  # would time out if the first transaction kept the lock
    assert len(read_handoffs(history_dir)) == 2


def test_lock_is_released_when_the_block_raises(history_dir: Path, clock: FixedClock) -> None:
    store = HandoffStore(history_dir, clock, lock_timeout_seconds=0.2)
    with pytest.raises(RuntimeError, match="boom"), store.transaction():
        raise RuntimeError("boom")
    _append(store, _record(1))
    assert len(read_handoffs(history_dir)) == 1


def test_history_dir_that_is_a_plain_file_is_a_store_error(
    tmp_path: Path, clock: FixedClock
) -> None:
    plain_file = tmp_path / "not-a-directory"
    plain_file.write_text("x", encoding="utf-8")
    with pytest.raises(HandoffStoreError):
        _append(HandoffStore(plain_file, clock), _record())


def test_invalid_json_line_renames_file_to_broken(history_dir: Path, clock: FixedClock) -> None:
    content = seed_handoffs(
        history_dir, [make_line(summary="Pedido 5 chegou riscado."), '{"protocol": "ENC-2026']
    )
    clock.advance(START.replace(hour=11) - START)
    store = HandoffStore(history_dir, clock)
    with store.transaction() as transaction:
        assert transaction.records == ()
        assert transaction.known_protocols == ("ENC-20260220-0001",)
        transaction.commit([_record(2)])
    broken = history_dir / "handoffs.jsonl.broken-20260220T110000"
    assert broken.read_bytes() == content
    assert [row["protocol"] for row in read_handoffs(history_dir)] == ["ENC-20260220-0002"]


def test_schema_invalid_line_renames_file_to_broken(history_dir: Path, clock: FixedClock) -> None:
    content = seed_handoffs(history_dir, ['{"protocol": "ENC-20260220-0001", "reason": "refund"}'])
    clock.advance(START.replace(hour=11) - START)
    store = HandoffStore(history_dir, clock)
    with store.transaction() as transaction:
        # The protocol cited in the invalid line still counts for the daily sequence.
        assert transaction.known_protocols == ("ENC-20260220-0001",)
        transaction.commit([_record(2)])
    assert (history_dir / "handoffs.jsonl.broken-20260220T110000").read_bytes() == content
    assert len(read_handoffs(history_dir)) == 1


@pytest.mark.parametrize(
    "bad_line",
    ["[1, 2]", '"text"', "42", "null", "{}", "not json at all", '{"a": '],
)
def test_any_line_that_is_not_a_valid_record_breaks_the_file(
    history_dir: Path, clock: FixedClock, bad_line: str
) -> None:
    seed_handoffs(history_dir, [make_line(), bad_line])
    with HandoffStore(history_dir, clock).transaction() as transaction:
        assert transaction.records == ()
    assert len(list(history_dir.glob("handoffs.jsonl.broken-*"))) == 1
    assert not (history_dir / "handoffs.jsonl").exists()


def test_line_that_is_not_utf8_breaks_the_file(history_dir: Path, clock: FixedClock) -> None:
    history_dir.mkdir()
    (history_dir / "handoffs.jsonl").write_bytes(b'{"protocol": "\xff\xfe"}\n')
    with HandoffStore(history_dir, clock).transaction() as transaction:
        assert transaction.records == ()
    assert len(list(history_dir.glob("handoffs.jsonl.broken-*"))) == 1


def test_blank_lines_are_ignored(history_dir: Path, clock: FixedClock) -> None:
    seed_handoffs(
        history_dir,
        [make_line(), "", "   ", make_line(protocol="ENC-20260220-0002", session_id="p7d2m4w9zt")],
    )
    with HandoffStore(history_dir, clock).transaction() as transaction:
        assert len(transaction.records) == 2
    assert list(history_dir.glob("handoffs.jsonl.broken-*")) == []


def test_extra_fields_are_ignored(history_dir: Path, clock: FixedClock) -> None:
    seed_handoffs(history_dir, [{**make_line(), "note": "extra"}])
    with HandoffStore(history_dir, clock).transaction() as transaction:
        assert len(transaction.records) == 1
    assert list(history_dir.glob("handoffs.jsonl.broken-*")) == []


def test_broken_name_gets_suffix_when_taken(history_dir: Path, clock: FixedClock) -> None:
    clock.advance(START.replace(hour=11) - START)
    first = seed_handoffs(history_dir, ["lixo um"])
    with HandoffStore(history_dir, clock).transaction():
        pass
    second = seed_handoffs(history_dir, ["lixo dois"])
    with HandoffStore(history_dir, clock).transaction():
        pass
    third = seed_handoffs(history_dir, ["lixo três"])
    with HandoffStore(history_dir, clock).transaction():
        pass
    assert (history_dir / "handoffs.jsonl.broken-20260220T110000").read_bytes() == first
    assert (history_dir / "handoffs.jsonl.broken-20260220T110000-2").read_bytes() == second
    assert (history_dir / "handoffs.jsonl.broken-20260220T110000-3").read_bytes() == third


def test_broken_rename_failure_is_a_store_error(
    history_dir: Path, clock: FixedClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    content = seed_handoffs(history_dir, ["lixo"])

    def failing_rename(self: Path, target: Path) -> Path:
        raise PermissionError("locked by another program")

    monkeypatch.setattr(Path, "rename", failing_rename)
    with pytest.raises(HandoffStoreError), HandoffStore(history_dir, clock).transaction():
        pass
    assert (history_dir / "handoffs.jsonl").read_bytes() == content


def test_concurrent_writes_from_threads_keep_file_valid(
    history_dir: Path, clock: FixedClock
) -> None:
    store = HandoffStore(history_dir, clock)
    errors: list[BaseException] = []

    def write(index: int) -> None:
        try:
            with store.transaction() as transaction:
                sequence = len(transaction.records) + 1
                record = _record(sequence, session_id=f"thread{index:04d}")
                transaction.commit([*transaction.records, record])
        except BaseException as error:  # noqa: BLE001 - reported to the main thread below
            errors.append(error)

    threads = [threading.Thread(target=write, args=(index,)) for index in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    rows = read_handoffs(history_dir)
    assert len(rows) == 20
    assert {row["session_id"] for row in rows} == {f"thread{index:04d}" for index in range(20)}
    assert [row["protocol"] for row in rows] == [f"ENC-20260220-{n:04d}" for n in range(1, 21)]


def test_handoff_files_are_gitignored() -> None:
    if shutil.which("git") is None:
        pytest.skip("git is not installed, cannot inspect ignore rules")
    paths = [
        ".history/handoffs.jsonl",
        ".history/handoffs.jsonl.lock",
        ".history/handoffs.jsonl.broken-20260220T110000",
    ]
    for path in paths:
        result = subprocess.run(
            ["git", "check-ignore", "-q", path], cwd=ROOT, capture_output=True, check=False
        )
        assert result.returncode == 0, path
    tracked = subprocess.run(
        ["git", "ls-files", ".history"], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert tracked.stdout == ""
