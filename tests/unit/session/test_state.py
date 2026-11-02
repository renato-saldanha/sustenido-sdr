"""Session state: the model (invariants, no phone) and the store round trip (SVC-STATE-*)."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from sustenido_sdr.session.models import RECENT_PRODUCTS_MAX, SessionState
from tests.unit.session.conftest import (
    NOW,
    NOW_ISO,
    PHONE,
    PHONE_MIDDLE,
    files_containing,
    read_raw,
    state_path,
    write_raw,
)

VERIFIED = {
    "verified_customer_id": 14,
    "verified_at": NOW,
    "pending_order_id": 8,
    "pending_order_at": NOW,
    "introduced": True,
}


def test_default_state_is_unverified() -> None:
    state = SessionState()
    assert state.verified_customer_id is None
    assert state.verified_at is None
    assert state.wrong_phone_attempts == 0
    assert state.verification_blocked is False
    assert state.pending_order_id is None
    assert state.pending_order_at is None
    assert state.recent_product_ids == []
    assert state.introduced is False


def test_state_roundtrip_keeps_customer_id_only(store, session_id, history_dir) -> None:
    store.append_turn(session_id, f"meu telefone é {PHONE}", "Obrigada!")
    state = SessionState(**VERIFIED).with_recent_product(95)
    assert store.save_state(session_id, state) == state

    loaded = store.load_state(session_id)
    assert loaded == state
    assert loaded.verified_at == NOW
    raw = read_raw(state_path(history_dir, session_id))
    assert raw == {
        "version": 1,
        "verified_customer_id": 14,
        "verified_at": NOW_ISO,
        "wrong_phone_attempts": 0,
        "verification_blocked": False,
        "pending_order_id": 8,
        "pending_order_at": NOW_ISO,
        "recent_product_ids": [95],
        "introduced": True,
    }
    assert files_containing(history_dir, PHONE_MIDDLE) == []


def test_state_model_has_no_phone_field() -> None:
    # The only field that mentions a phone is the attempts counter, which is a number.
    phone_fields = [name for name in SessionState.model_fields if "phone" in name]
    assert phone_fields == ["wrong_phone_attempts"]
    assert SessionState.model_fields["wrong_phone_attempts"].annotation is int


def test_state_rejects_unknown_field() -> None:
    with pytest.raises(ValidationError) as raised:
        SessionState(phone=PHONE)
    assert PHONE_MIDDLE not in str(raised.value)


def test_state_rejects_phone_and_keeps_previous_file(store, session_id, history_dir) -> None:
    store.save_state(session_id, SessionState(**VERIFIED))
    before = state_path(history_dir, session_id).read_bytes()
    with pytest.raises(ValidationError):
        store.save_state(session_id, SessionState(verified_customer_id=14, phone=PHONE))
    assert state_path(history_dir, session_id).read_bytes() == before
    assert files_containing(history_dir, PHONE_MIDDLE) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"verified_customer_id": 14},
        {"verified_at": NOW},
        {"pending_order_id": 8},
        {"pending_order_at": NOW},
        {"verified_customer_id": 14, "verified_at": NOW.replace(tzinfo=None)},
        {"verified_customer_id": 0, "verified_at": NOW},
        {"pending_order_id": 0, "pending_order_at": NOW},
        {"wrong_phone_attempts": -1},
        {"recent_product_ids": [1, 2, 3, 4]},
        {"recent_product_ids": [5, 5]},
        {"version": 2},
        {"verified_customer_id": "14", "verified_at": NOW},
        {"verification_blocked": "yes"},
    ],
)
def test_state_invariants(fields) -> None:
    with pytest.raises(ValidationError):
        SessionState(**fields)


def test_recent_products_keeps_last_three_without_repeats() -> None:
    state = SessionState()
    seen = []
    for product_id in (90, 94, 95, 121, 94):
        state = state.with_recent_product(product_id)
        seen.append(list(state.recent_product_ids))
    assert RECENT_PRODUCTS_MAX == 3
    assert seen == [[90], [90, 94], [90, 94, 95], [94, 95, 121], [95, 121, 94]]


def test_recent_products_through_the_store(store, session_id) -> None:
    state = store.load_state(session_id)
    for product_id in (90, 94, 95, 121, 94):
        state = store.save_state(session_id, state.with_recent_product(product_id))
        assert len(store.load_state(session_id).recent_product_ids) <= 3
    assert store.load_state(session_id).recent_product_ids == [95, 121, 94]


def test_state_is_read_from_disk_every_time(store, session_id, history_dir: Path) -> None:
    store.save_state(session_id, SessionState(**VERIFIED))
    write_raw(
        state_path(history_dir, session_id),
        {**read_raw(state_path(history_dir, session_id)), "introduced": False},
    )
    assert store.load_state(session_id).introduced is False


def test_state_is_immutable() -> None:
    state = SessionState()
    with pytest.raises(ValidationError):
        state.introduced = True  # type: ignore[misc]
