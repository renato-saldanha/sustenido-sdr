"""A failed write leaves the previous files intact and nothing only in memory (SVC-WRITE-FAILURE-*,
SVC-ATOMIC-WRITE-01 and -02)."""

from __future__ import annotations

import errno
import logging
import os

import pytest

from sustenido_sdr.session.errors import HistoryWriteError
from sustenido_sdr.session.models import SessionState
from sustenido_sdr.session.store import SessionStore
from tests.unit.session.conftest import (
    NOW,
    PHONE_MIDDLE,
    messages_path,
    read_raw,
    state_path,
    tree,
    write_raw,
)


@pytest.fixture
def populated(store, session_id):
    store.append_turn(session_id, "c1", "m1")
    return session_id


@pytest.fixture
def broken_store(populated, history_dir, clock, failing_writer):
    """Same directory, now with a writer that always fails with ENOSPC."""
    return SessionStore(history_dir, clock, writer=failing_writer)


def test_failed_state_write_leaves_customer_unverified(
    broken_store, populated, history_dir, caplog
) -> None:
    caplog.set_level(logging.DEBUG)
    verified = SessionState(verified_customer_id=14, verified_at=NOW)
    with pytest.raises(HistoryWriteError) as raised:
        broken_store.save_state(populated, verified)
    assert raised.value.code == "HISTORY_WRITE_FAILED"
    assert broken_store.load_state(populated).verified_customer_id is None
    assert read_raw(state_path(history_dir, populated))["verified_customer_id"] is None
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert len(errors) == 1
    assert "OSError" in errors[0].getMessage()
    assert "verified_customer_id" not in errors[0].getMessage()
    assert "verified" not in errors[0].getMessage()


def test_failed_turn_write_keeps_context(broken_store, populated, history_dir) -> None:
    with pytest.raises(HistoryWriteError):
        broken_store.append_turn(populated, "c2", "m2")
    assert [m.text for m in broken_store.context(populated)] == ["c1", "m1"]
    assert read_raw(messages_path(history_dir, populated))["messages"][0]["text"] == "c1"


def test_failed_create_returns_no_id(broken_store, history_dir) -> None:
    before = tree(history_dir)
    with pytest.raises(HistoryWriteError):
        broken_store.create_session()
    assert tree(history_dir) == before


def test_failed_clear_keeps_messages(broken_store, populated) -> None:
    with pytest.raises(HistoryWriteError):
        broken_store.clear_messages(populated)
    assert len(broken_store.context(populated)) == 2


def test_failed_second_file_of_create_removes_the_first(history_dir, clock) -> None:
    """The state is written first; if the messages file then fails, no orphan state stays."""
    calls: list[str] = []

    class FailsOnSecond:
        def write_json(self, path, payload):
            calls.append(path.name)
            if len(calls) == 2:
                raise OSError(errno.ENOSPC, "No space left on device")
            path.parent.mkdir(parents=True, exist_ok=True)
            write_raw(path, payload)

    store = SessionStore(history_dir, clock, writer=FailsOnSecond())
    with pytest.raises(HistoryWriteError):
        store.create_session()
    assert calls[0].endswith(".state.json")
    assert calls[1].endswith(".json") and not calls[1].endswith(".state.json")
    assert tree(history_dir) == ["sessions"]


def test_write_failure_logged_without_content(broken_store, populated, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    with pytest.raises(HistoryWriteError):
        broken_store.append_turn(populated, f"meu fone {PHONE_MIDDLE}0123", "segredo da resposta")
    assert "segredo" not in caplog.text
    assert PHONE_MIDDLE not in caplog.text
    assert "OSError" in caplog.text
    assert f"{populated}.json" in caplog.text


def test_failed_rename_keeps_previous_messages_and_no_temp(
    store, populated, history_dir, monkeypatch
) -> None:
    def fail(src, dst):
        raise OSError(errno.EIO, "rename failed")

    monkeypatch.setattr(os, "replace", fail)
    with pytest.raises(HistoryWriteError) as raised:
        store.append_turn(populated, "c2", "m2")
    monkeypatch.undo()
    assert raised.value.code == "HISTORY_WRITE_FAILED"
    stored = read_raw(messages_path(history_dir, populated))["messages"]
    assert [m["text"] for m in stored] == ["c1", "m1"]
    assert not [p for p in (history_dir / "sessions").iterdir() if ".tmp-" in p.name]
    assert [m.text for m in store.context(populated)] == ["c1", "m1"]


def test_leftover_partial_temp_is_not_read(store, populated, history_dir) -> None:
    leftover = history_dir / "sessions" / f"{populated}.json.tmp-0000abcd"
    leftover.write_text('{"version": 1, "messages": [{"role": "customer", "te', encoding="utf-8")
    assert [m.text for m in store.context(populated)] == ["c1", "m1"]
    assert not [p for p in (history_dir / "sessions").iterdir() if ".broken-" in p.name]
    assert leftover.exists()
