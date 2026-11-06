"""Messages of a session: window, cap, roles, metadata, UTF-8, phone mask (SVC-HISTORY-*)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sustenido_sdr.session.models import SessionState
from tests.unit.session.conftest import (
    NOW,
    NOW_ISO,
    PHONE,
    PHONE_MIDDLE,
    files_containing,
    messages_path,
    read_raw,
    seed_messages,
    state_path,
)


def _turns(store, session_id: str, count: int) -> None:
    for number in range(1, count + 1):
        store.append_turn(session_id, f"c{number}", f"m{number}")


def test_context_is_last_12_in_order(store, session_id) -> None:
    _turns(store, session_id, 15)
    context = store.context(session_id)
    assert [m.text for m in context] == [
        "c10", "m10", "c11", "m11", "c12", "m12", "c13", "m13", "c14", "m14", "c15", "m15",
    ]  # fmt: skip
    assert [m.role.value for m in context] == ["customer", "assistant"] * 6


def test_context_with_fewer_than_12_returns_all(store, session_id) -> None:
    _turns(store, session_id, 2)
    assert [m.text for m in store.context(session_id)] == ["c1", "m1", "c2", "m2"]


def test_file_keeps_at_most_200_dropping_oldest(store, session_id, history_dir) -> None:
    seed_messages(history_dir, session_id, 199)
    store.append_turn(session_id, "c-novo", "m-novo")
    stored = read_raw(messages_path(history_dir, session_id))["messages"]
    assert len(stored) == 200
    assert stored[0]["text"] == "n002"
    assert [m["text"] for m in stored[-2:]] == ["c-novo", "m-novo"]
    context = store.context(session_id)
    assert len(context) == 12
    assert [m.text for m in context[-2:]] == ["c-novo", "m-novo"]


def test_turn_records_roles_timestamps_and_metadata(store, session_id, history_dir) -> None:
    store.append_turn(
        session_id,
        "cadê o pedido 8?",
        "Seu pedido 8 está *enviado*.",
        intents=["order"],
        sources=["order"],
    )
    raw = read_raw(messages_path(history_dir, session_id))
    assert raw["messages"] == [
        {"role": "customer", "text": "cadê o pedido 8?", "at": NOW_ISO},
        {
            "role": "assistant",
            "text": "Seu pedido 8 está *enviado*.",
            "at": NOW_ISO,
            "intents": ["order"],
            "sources": ["order"],
        },
    ]
    assert raw["version"] == 1
    assert raw["session_id"] == session_id
    assert raw["created_at"] == NOW_ISO


def test_turn_without_metadata_omits_the_keys(store, session_id, history_dir) -> None:
    store.append_turn(session_id, "oi", "olá")
    assistant = read_raw(messages_path(history_dir, session_id))["messages"][1]
    assert "intents" not in assistant
    assert "sources" not in assistant


def test_text_written_as_utf8_without_escapes(store, session_id, history_dir) -> None:
    store.append_turn(session_id, "cadê o pedido 8?", "Já te conto, João.")
    text = messages_path(history_dir, session_id).read_bytes().decode("utf-8")
    assert "cadê o pedido 8?" in text
    assert "\\u00ea" not in text


def test_customer_and_assistant_share_one_timestamp_and_one_write(
    store, session_id, history_dir
) -> None:
    store.append_turn(session_id, "c1", "m1")
    first, second = read_raw(messages_path(history_dir, session_id))["messages"]
    assert first["at"] == second["at"] == NOW_ISO


@pytest.mark.parametrize(
    "typed",
    [PHONE, "67 99789-0123", "+55 (67) 99789-0123", "5567997890123"],
)
def test_customer_phone_masked_on_disk(store, session_id, history_dir, typed) -> None:
    store.append_turn(session_id, f"meu telefone é {typed}", "Anotado.")
    stored = read_raw(messages_path(history_dir, session_id))["messages"][0]["text"]
    assert stored == "meu telefone é (67) *****-0123"
    assert store.context(session_id)[0].text == "meu telefone é (67) *****-0123"
    assert files_containing(history_dir, PHONE_MIDDLE) == []


def test_assistant_text_keeps_store_phone(store, session_id, history_dir) -> None:
    store.append_turn(session_id, "qual o whatsapp?", "Chama a gente no WhatsApp (67) 3321-4500.")
    assistant = read_raw(messages_path(history_dir, session_id))["messages"][1]["text"]
    assert assistant == "Chama a gente no WhatsApp (67) 3321-4500."


def test_recent_messages_returns_last_n(store, session_id) -> None:
    _turns(store, session_id, 15)
    recent = store.recent_messages(session_id, 6)
    assert [m.text for m in recent] == ["c13", "m13", "c14", "m14", "c15", "m15"]
    for message in recent:
        assert message.role.value in {"customer", "assistant"}
        assert message.text
        assert message.at.isoformat() == NOW_ISO


def test_recent_messages_rejects_out_of_range(store, session_id) -> None:
    _turns(store, session_id, 1)
    for limit in (0, 201, -1):
        with pytest.raises(ValueError):
            store.recent_messages(session_id, limit)
    assert [m.text for m in store.recent_messages(session_id, 200)] == ["c1", "m1"]
    assert [m.text for m in store.recent_messages(session_id, 1)] == ["m1"]


def test_messages_and_state_in_separate_files(store, session_id, history_dir) -> None:
    store.append_turn(session_id, "quanto custa o GD20?", "O GD20 sai por R$ 2.199,00.")
    store.save_state(session_id, SessionState(verified_customer_id=14, verified_at=NOW))
    messages = read_raw(messages_path(history_dir, session_id))
    state = read_raw(state_path(history_dir, session_id))
    assert len(messages["messages"]) == 2
    assert "verified_customer_id" not in messages
    assert state["verified_customer_id"] == 14
    assert "messages" not in state


def test_append_messages_takes_role_text_pairs(store, session_id) -> None:
    store.append_messages(session_id, [("customer", f"ligue {PHONE}"), ("assistant", "ok")])
    assert [(m.role.value, m.text) for m in store.context(session_id)] == [
        ("customer", "ligue (67) *****-0123"),
        ("assistant", "ok"),
    ]


def test_append_messages_rejects_unknown_role_without_writing(store, session_id) -> None:
    with pytest.raises(ValueError):
        store.append_messages(session_id, [("customer", "oi"), ("system", "x")])
    assert store.context(session_id) == []


def test_clear_messages_keeps_state_and_session(store, session_id, history_dir) -> None:
    _turns(store, session_id, 2)
    store.save_state(session_id, SessionState(introduced=True))
    store.clear_messages(session_id)
    assert store.context(session_id) == []
    assert store.load_state(session_id).introduced is True
    assert store.require_session(session_id) == session_id
    assert read_raw(messages_path(history_dir, session_id))["created_at"] == NOW_ISO


def test_each_read_goes_to_disk(store, session_id, history_dir: Path) -> None:
    seed_messages(history_dir, session_id, 4)
    assert [m.text for m in store.context(session_id)] == ["n001", "n002", "n003", "n004"]
    seed_messages(history_dir, session_id, 2)
    assert [m.text for m in store.context(session_id)] == ["n001", "n002"]


@pytest.mark.parametrize(
    ("customer_text", "assistant_text"),
    [("oi", ""), ("", "olá"), ("", "")],
)
def test_append_turn_with_empty_text_raises_typed_error_and_writes_nothing(
    store, session_id, history_dir, customer_text, assistant_text
) -> None:
    from sustenido_sdr.session.errors import InvalidMessageError, SessionError

    before = read_raw(messages_path(history_dir, session_id))
    with pytest.raises(InvalidMessageError) as raised:
        store.append_turn(session_id, customer_text, assistant_text)
    assert isinstance(raised.value, SessionError)
    assert raised.value.code == "INVALID_MESSAGE"
    # Regra 14: fixed message, no cause or context (the pydantic error could echo the input).
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert raised.value.__suppress_context__ is False
    assert read_raw(messages_path(history_dir, session_id)) == before


def test_append_messages_with_empty_text_raises_typed_error(store, session_id) -> None:
    from sustenido_sdr.session.errors import InvalidMessageError

    with pytest.raises(InvalidMessageError):
        store.append_messages(session_id, [("customer", "oi"), ("assistant", "")])
    assert store.context(session_id) == []
