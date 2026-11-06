"""JSON file layer: atomic write, retries, three-way read, quarantine (SVC-ATOMIC-WRITE-*)."""

from __future__ import annotations

import errno
import os
import threading
from datetime import timedelta
from pathlib import Path

import pytest

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.session.files import (
    _IO_LOCKS,
    REPLACE_RETRY_ATTEMPTS,
    AtomicJsonWriter,
    FileState,
    file_lock,
    quarantine,
    read_json,
)
from tests.unit.session.conftest import NOW, QUARANTINE_STAMP, read_raw, tree


def _writer() -> AtomicJsonWriter:
    return AtomicJsonWriter(sleep=lambda seconds: None)


def _failing_replace(error: OSError, calls: list[int] | None = None):
    def replace(src, dst):
        if calls is not None:
            calls.append(1)
        raise error

    return replace


def test_write_creates_parent_directories_and_utf8_without_escapes(tmp_path: Path) -> None:
    target = tmp_path / "a" / "b" / "file.json"
    _writer().write_json(target, {"text": "cadê o pedido?"})
    assert "cadê o pedido?" in target.read_text(encoding="utf-8")
    assert read_raw(target) == {"text": "cadê o pedido?"}
    assert tree(tmp_path / "a" / "b") == ["file.json"]


def test_replace_failure_keeps_previous_file(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "file.json"
    _writer().write_json(target, {"v": 1})
    monkeypatch.setattr(os, "replace", _failing_replace(OSError(errno.EIO, "boom")))
    with pytest.raises(OSError):
        _writer().write_json(target, {"v": 2})
    monkeypatch.undo()
    assert read_raw(target) == {"v": 1}


def test_no_temp_file_left_after_failure(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "file.json"
    _writer().write_json(target, {"v": 1})
    monkeypatch.setattr(os, "replace", _failing_replace(OSError(errno.EIO, "boom")))
    with pytest.raises(OSError):
        _writer().write_json(target, {"v": 2})
    monkeypatch.undo()
    assert tree(tmp_path) == ["file.json"]


def test_leftover_partial_temp_is_ignored(tmp_path: Path) -> None:
    target = tmp_path / "file.json"
    _writer().write_json(target, {"v": 1})
    (tmp_path / "file.json.tmp-0000abcd").write_text('{"v": ', encoding="utf-8")
    assert read_json(target).data == {"v": 1}
    _writer().write_json(target, {"v": 2})
    assert read_raw(target) == {"v": 2}


def test_replace_retries_on_permission_error(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "file.json"
    real_replace = os.replace
    calls: list[int] = []

    def flaky(src, dst):
        calls.append(1)
        if len(calls) <= 2:
            raise PermissionError(errno.EACCES, "sharing violation")
        real_replace(src, dst)

    sleeps: list[float] = []
    monkeypatch.setattr(os, "replace", flaky)
    AtomicJsonWriter(sleep=sleeps.append).write_json(target, {"v": 1})
    monkeypatch.undo()
    assert len(calls) == 3
    assert sleeps == [0.05, 0.05]
    assert read_raw(target) == {"v": 1}


def test_replace_gives_up_after_three_attempts(tmp_path: Path, monkeypatch) -> None:
    calls: list[int] = []
    error = PermissionError(errno.EACCES, "sharing violation")
    monkeypatch.setattr(os, "replace", _failing_replace(error, calls))
    with pytest.raises(PermissionError):
        _writer().write_json(tmp_path / "file.json", {"v": 1})
    monkeypatch.undo()
    assert len(calls) == REPLACE_RETRY_ATTEMPTS == 3
    assert tree(tmp_path) == []


def test_other_os_errors_are_not_retried(tmp_path: Path, monkeypatch) -> None:
    calls: list[int] = []
    error = OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(os, "replace", _failing_replace(error, calls))
    with pytest.raises(OSError):
        _writer().write_json(tmp_path / "file.json", {"v": 1})
    monkeypatch.undo()
    assert len(calls) == 1


def test_read_json_tells_absent_readable_and_unreadable(tmp_path: Path) -> None:
    assert read_json(tmp_path / "none.json").state is FileState.ABSENT
    (tmp_path / "ok.json").write_text('{"a": 1}', encoding="utf-8")
    ok = read_json(tmp_path / "ok.json")
    assert (ok.state, ok.data) == (FileState.READABLE, {"a": 1})
    (tmp_path / "truncated.json").write_text('{"a": ', encoding="utf-8")
    assert read_json(tmp_path / "truncated.json").state is FileState.UNREADABLE
    (tmp_path / "latin1.json").write_bytes('{"a": "ê"}'.encode("latin-1"))
    assert read_json(tmp_path / "latin1.json").state is FileState.UNREADABLE
    (tmp_path / "empty.json").write_bytes(b"")
    assert read_json(tmp_path / "empty.json").state is FileState.UNREADABLE


def test_quarantine_name_uses_app_clock_and_avoids_collision(tmp_path: Path) -> None:
    clock = FixedClock(NOW)
    broken = tmp_path / "s.json"
    broken.write_text("one", encoding="utf-8")
    first = quarantine(broken, clock)
    assert first.name == f"s.json.broken-{QUARANTINE_STAMP}"
    assert first.read_text(encoding="utf-8") == "one"
    assert not broken.exists()

    broken.write_text("two", encoding="utf-8")
    assert quarantine(broken, clock).name == f"s.json.broken-{QUARANTINE_STAMP}-1"
    broken.write_text("three", encoding="utf-8")
    assert quarantine(broken, clock).name == f"s.json.broken-{QUARANTINE_STAMP}-2"
    assert first.read_text(encoding="utf-8") == "one"

    clock.advance(timedelta(seconds=75))
    broken.write_text("four", encoding="utf-8")
    assert quarantine(broken, clock).name == "s.json.broken-20261031T100115"


def test_file_lock_is_shared_by_path_and_released(tmp_path: Path) -> None:
    inside = threading.Event()
    release = threading.Event()

    def holder() -> None:
        with file_lock(tmp_path / "x.json"):
            inside.set()
            release.wait(5)

    thread = threading.Thread(target=holder)
    thread.start()
    assert inside.wait(5)
    # Another spelling of the same path hits the same lock; another file is free.
    same_file = os.path.normcase(os.path.abspath(tmp_path / "sub" / ".." / "x.json"))
    assert _IO_LOCKS.acquire(same_file, 0.1) is False
    with file_lock(tmp_path / "y.json"):
        pass
    release.set()
    thread.join(5)
    assert len(_IO_LOCKS) == 0
