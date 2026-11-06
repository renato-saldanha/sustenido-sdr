"""Unreadable files: quarantine and restart (SVC-RECOVERY-*)."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from sustenido_sdr.session.models import SessionState
from sustenido_sdr.session.store import SessionStore
from tests.unit.session.conftest import (
    NOW,
    NOW_ISO,
    PHONE,
    PHONE_MIDDLE,
    QUARANTINE_STAMP,
    files_containing,
    messages_path,
    read_raw,
    state_path,
    write_raw,
)

TRUNCATED_MESSAGES = '{"version": 1, "messages": ['


@pytest.fixture
def populated(store, session_id):
    """Two turns and a verified state with one wrong attempt and a pending order."""
    store.append_turn(session_id, "c1", "m1")
    store.append_turn(session_id, "c2", "m2")
    store.save_state(
        session_id,
        SessionState(
            verified_customer_id=14,
            verified_at=NOW,
            wrong_phone_attempts=1,
            pending_order_id=8,
            pending_order_at=NOW,
        ),
    )
    return session_id


def _broken(history_dir: Path, session_id: str, name: str) -> list[Path]:
    return sorted((history_dir / "sessions").glob(f"{session_id}.{name}.broken-*"))


def test_corrupt_messages_file_quarantined_and_session_restarts(
    store, populated, history_dir, caplog
) -> None:
    caplog.set_level(logging.WARNING)
    write_raw(messages_path(history_dir, populated), TRUNCATED_MESSAGES)
    assert store.context(populated) == []
    quarantined = history_dir / "sessions" / f"{populated}.json.broken-{QUARANTINE_STAMP}"
    assert quarantined.read_text(encoding="utf-8") == TRUNCATED_MESSAGES
    fresh = read_raw(messages_path(history_dir, populated))
    assert fresh["messages"] == []
    assert fresh["session_id"] == populated
    assert store.require_session(populated) == populated
    warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warnings) == 1
    assert quarantined.name in warnings[0].getMessage()
    assert "messages" not in warnings[0].getMessage()


def test_corrupt_messages_clears_verification_keeps_counters(store, populated, history_dir) -> None:
    write_raw(messages_path(history_dir, populated), TRUNCATED_MESSAGES)
    store.context(populated)
    state = store.load_state(populated)
    assert state.verified_customer_id is None
    assert state.verified_at is None
    assert state.pending_order_id is None
    assert state.pending_order_at is None
    assert state.wrong_phone_attempts == 1


def test_corrupt_messages_keep_the_session_block(store, session_id, history_dir) -> None:
    store.save_state(session_id, SessionState(verification_blocked=True, wrong_phone_attempts=3))
    write_raw(messages_path(history_dir, session_id), "not json")
    store.append_turn(session_id, "oi", "olá")
    state = store.load_state(session_id)
    assert state.verification_blocked is True
    assert state.wrong_phone_attempts == 3


def test_corrupt_state_file_defaults_to_unverified(store, populated, history_dir, caplog) -> None:
    caplog.set_level(logging.WARNING)
    write_raw(state_path(history_dir, populated), "isto não é json")
    state = store.load_state(populated)
    assert state == SessionState()
    quarantined = history_dir / "sessions" / f"{populated}.state.json.broken-{QUARANTINE_STAMP}"
    assert quarantined.read_text(encoding="utf-8") == "isto não é json"
    assert read_raw(state_path(history_dir, populated))["verified_customer_id"] is None
    assert [m.text for m in store.context(populated)] == ["c1", "m1", "c2", "m2"]
    assert any(quarantined.name in r.getMessage() for r in caplog.records)


def test_state_with_unknown_key_is_corrupt(store, populated, history_dir) -> None:
    corrupt = {**read_raw(state_path(history_dir, populated)), "phone": PHONE}
    write_raw(state_path(history_dir, populated), corrupt)
    assert store.load_state(populated).verified_customer_id is None
    assert len(_broken(history_dir, populated, "state.json")) == 1
    assert "phone" not in read_raw(state_path(history_dir, populated))


@pytest.mark.parametrize(
    "change",
    [
        {"version": 2},
        {"verified_at": "2026-10-31T10:00:00"},
        {"verified_at": None},
        {"recent_product_ids": [1, 2, 3, 4]},
    ],
)
def test_state_out_of_schema_is_corrupt(store, populated, history_dir, change) -> None:
    write_raw(
        state_path(history_dir, populated),
        {**read_raw(state_path(history_dir, populated)), **change},
    )
    assert store.load_state(populated).verified_customer_id is None
    assert len(_broken(history_dir, populated, "state.json")) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"session_id": "bbbbbbbbbb"},
        {"version": 2},
        {"created_at": "2026-10-31T10:00:00"},
        {"unexpected": 1},
        {"messages": [{"role": "system", "text": "x", "at": NOW_ISO}]},
        {"messages": [{"role": "customer", "text": "", "at": NOW_ISO}]},
        {"messages": [{"role": "customer", "text": "x", "at": "2026-10-31T10:00:00"}]},
        {"messages": [{"role": "customer", "text": "x", "at": NOW_ISO, "intents": ["order"]}]},
        {"messages": "nope"},
    ],
)
def test_messages_out_of_schema_are_corrupt(store, populated, history_dir, change) -> None:
    write_raw(
        messages_path(history_dir, populated),
        {**read_raw(messages_path(history_dir, populated)), **change},
    )
    assert store.context(populated) == []
    assert len(_broken(history_dir, populated, "json")) == 1


def test_session_id_mismatch_is_corrupt(store, populated, history_dir) -> None:
    seed = read_raw(messages_path(history_dir, populated))
    write_raw(messages_path(history_dir, populated), {**seed, "session_id": "bbbbbbbbbb"})
    assert store.context(populated) == []
    assert len(_broken(history_dir, populated, "json")) == 1
    assert read_raw(messages_path(history_dir, populated))["session_id"] == populated


def test_messages_not_in_utf8_are_corrupt(store, populated, history_dir) -> None:
    messages_path(history_dir, populated).write_bytes('{"version": 1, "x": "ê"}'.encode("latin-1"))
    assert store.context(populated) == []
    assert len(_broken(history_dir, populated, "json")) == 1


def test_second_corruption_in_same_second_gets_new_name(store, populated, history_dir) -> None:
    sessions = history_dir / "sessions"
    first = sessions / f"{populated}.json.broken-{QUARANTINE_STAMP}"
    first.write_text("original quarantine", encoding="utf-8")
    write_raw(messages_path(history_dir, populated), '{"version": 1')
    assert store.context(populated) == []
    names = [p.name for p in _broken(history_dir, populated, "json")]
    assert len(names) == 2
    other = next(n for n in names if n != first.name)
    assert other.startswith(f"{populated}.json.broken-{QUARANTINE_STAMP}-")
    assert first.read_text(encoding="utf-8") == "original quarantine"


def test_quarantine_logs_warning_without_content(store, populated, history_dir, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    secret_text = f"conteúdo secreto {PHONE_MIDDLE}"
    write_raw(messages_path(history_dir, populated), secret_text)
    store.context(populated)
    assert "secreto" not in caplog.text
    assert PHONE_MIDDLE not in caplog.text
    assert any(r.levelno == logging.WARNING for r in caplog.records)


def test_failed_state_reset_keeps_the_corrupt_messages_file(
    store, populated, history_dir, failing_writer, clock
) -> None:
    """If the verification cannot be cleared on disk, nothing is quarantined (Regra 9)."""
    from sustenido_sdr.session.errors import HistoryWriteError

    write_raw(messages_path(history_dir, populated), TRUNCATED_MESSAGES)
    broken_store = SessionStore(history_dir, clock, writer=failing_writer)
    with pytest.raises(HistoryWriteError):
        broken_store.context(populated)
    assert messages_path(history_dir, populated).read_text(encoding="utf-8") == TRUNCATED_MESSAGES
    assert _broken(history_dir, populated, "json") == []
    assert read_raw(state_path(history_dir, populated))["verified_customer_id"] == 14


def test_failed_recreation_makes_the_session_not_found(
    store, populated, history_dir, failing_writer, clock
) -> None:
    """With no verification to clear, a failed rewrite leaves the session gone, not half-alive."""
    from sustenido_sdr.session.errors import SessionNotFoundError

    store.save_state(populated, SessionState())
    write_raw(messages_path(history_dir, populated), TRUNCATED_MESSAGES)
    broken_store = SessionStore(history_dir, clock, writer=failing_writer)
    with pytest.raises(SessionNotFoundError):
        broken_store.context(populated)
    assert not messages_path(history_dir, populated).exists()
    with pytest.raises(SessionNotFoundError):
        store.require_session(populated)
    assert files_containing(history_dir, PHONE_MIDDLE) == []
