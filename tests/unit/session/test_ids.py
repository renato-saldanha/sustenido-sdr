"""Session IDs: issuing (SVC-SESSION-ID-01) and the two validation steps (-03 to -05)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from sustenido_sdr.session import ids
from sustenido_sdr.session.errors import InvalidSessionIdError, SessionNotFoundError
from sustenido_sdr.session.ids import (
    SESSION_ID_ALPHABET,
    SESSION_ID_LENGTH,
    has_issued_shape,
    is_well_formed,
    new_session_id,
)
from tests.unit.session.conftest import PHONE_MIDDLE, tree

# Oracle written by hand from the PRD and the F11 spec §3, not derived from the code.
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
PRD_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
SAMPLE = 2000


def test_alphabet_and_length_are_the_documented_ones() -> None:
    assert SESSION_ID_ALPHABET == ALPHABET
    assert len(set(ALPHABET)) == 32
    assert SESSION_ID_LENGTH == 10


def test_new_ids_are_unique_and_well_formed() -> None:
    generated = [new_session_id() for _ in range(SAMPLE)]
    assert len(set(generated)) == SAMPLE
    for session_id in generated:
        assert len(session_id) == 10
        assert set(session_id) <= set(ALPHABET)
        assert PRD_PATTERN.match(session_id)
        assert is_well_formed(session_id)
        assert has_issued_shape(session_id)


def test_new_ids_have_no_sequential_pattern() -> None:
    generated = [new_session_id() for _ in range(SAMPLE)]
    ascending = sum(1 for a, b in zip(generated, generated[1:], strict=False) if b > a)
    assert 0.40 <= ascending / (SAMPLE - 1) <= 0.60


def test_every_alphabet_char_appears_at_every_position() -> None:
    generated = [new_session_id() for _ in range(SAMPLE)]
    for position in range(10):
        assert {session_id[position] for session_id in generated} == set(ALPHABET)


def test_ids_come_from_a_cryptographic_source() -> None:
    source = Path(ids.__file__).read_text(encoding="utf-8")
    assert "import secrets" in source
    assert "import random" not in source


def test_well_formed_follows_the_prd_pattern() -> None:
    for good in ("abc123", "aaaaaa", "A_b-C9", "a" * 64, "k3f9a2x7qm"):
        assert is_well_formed(good), good
    for bad in ("abc12", "a" * 65, "../etc", "abc def1", "k3f9a2x7qm.json", "", "k3f9a2x7qm\n"):
        assert not is_well_formed(bad), repr(bad)


def test_issued_shape_is_exact_and_case_sensitive() -> None:
    assert has_issued_shape("k3f9a2x7qm")
    for other in ("aaaaaa", "K3F9A2X7QM", "k3f9a2x7q", "k3f9a2x7qmm", "k3f9a2x7qi", "k3f9a2x7q_"):
        assert not has_issued_shape(other), other


# --- validation through the store (SVC-SESSION-ID-02 to -05) ---

MALFORMED = ["abc12", "a" * 65, "../etc", "abc def1", "k3f9a2x7qm.json", ""]


def test_create_session_returns_issued_id_with_both_files_and_default_state(
    store, history_dir
) -> None:
    session_id = store.create_session()
    assert has_issued_shape(session_id)
    assert tree(history_dir) == [
        "sessions",
        f"sessions/{session_id}.json",
        f"sessions/{session_id}.state.json",
    ]
    assert store.context(session_id) == []
    state = store.load_state(session_id)
    assert state.verified_customer_id is None
    assert state.verified_at is None
    assert state.pending_order_id is None
    assert state.wrong_phone_attempts == 0
    assert state.verification_blocked is False
    assert state.introduced is False
    assert store.require_session(session_id) == session_id


@pytest.mark.parametrize("bad", MALFORMED)
def test_malformed_ids_rejected_without_files(store, history_dir, bad) -> None:
    with pytest.raises(InvalidSessionIdError) as raised:
        store.require_session(bad)
    assert raised.value.code == "INVALID_SESSION_ID"
    assert bad not in str(raised.value) or bad == ""
    assert tree(history_dir) == []


def test_well_formed_unissued_ids_not_found(store, history_dir) -> None:
    for unissued in ("aaaaaa", "aaaaaaaaaa", "b" * 64):
        with pytest.raises(SessionNotFoundError) as raised:
            store.require_session(unissued)
        assert raised.value.code == "SESSION_NOT_FOUND"
    assert tree(history_dir) == []


def test_uppercase_variant_of_issued_id_not_found(store, history_dir) -> None:
    # An ID of only digits is the same in upper case: draw until the ID has a letter.
    session_id = next(
        candidate
        for candidate in (store.create_session() for _ in range(50))
        if candidate.upper() != candidate
    )
    before = tree(history_dir)
    with pytest.raises(SessionNotFoundError):
        store.require_session(session_id.upper())
    assert tree(history_dir) == before
    assert store.require_session(session_id) == session_id


def test_operations_on_unissued_id_create_nothing(store, history_dir) -> None:
    from sustenido_sdr.session.models import SessionState

    ghost = "aaaaaaaaaa"
    operations = [
        lambda: store.context(ghost),
        lambda: store.recent_messages(ghost, 6),
        lambda: store.append_turn(ghost, "oi", "olá"),
        lambda: store.append_messages(ghost, [("customer", "oi")]),
        lambda: store.clear_messages(ghost),
        lambda: store.load_state(ghost),
        lambda: store.save_state(ghost, SessionState()),
        lambda: store.chat_history(ghost),
    ]
    for operation in operations:
        with pytest.raises(SessionNotFoundError):
            operation()
    assert tree(history_dir) == []


def test_error_message_never_echoes_id(store, caplog) -> None:
    id_with_phone_digits = f"x{PHONE_MIDDLE}0123"
    unissued_with_digits = f"{PHONE_MIDDLE}0123"
    malformed_with_digits = f"{PHONE_MIDDLE}0123 .."
    caplog.set_level(logging.DEBUG)
    for value in (id_with_phone_digits, unissued_with_digits, malformed_with_digits):
        with pytest.raises((InvalidSessionIdError, SessionNotFoundError)) as raised:
            store.require_session(value)
        assert PHONE_MIDDLE not in str(raised.value)
        assert PHONE_MIDDLE not in repr(raised.value)
    assert PHONE_MIDDLE not in caplog.text
