"""LangChain-compatible history on top of the store (SVC-HISTORY-06 and -07)."""

from __future__ import annotations

import pytest
from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from sustenido_sdr.session.models import SessionState
from sustenido_sdr.session.store import SessionStore
from tests.unit.session.conftest import (
    PHONE,
    PHONE_MIDDLE,
    files_containing,
    messages_path,
    read_raw,
)


@pytest.fixture
def history(store, session_id):
    return store.chat_history(session_id)


def test_is_langchain_message_history(history) -> None:
    assert isinstance(history, BaseChatMessageHistory)


def test_add_messages_maps_human_and_ai_roles(history, session_id, history_dir, clock) -> None:
    history.add_messages(
        [
            HumanMessage(content="quanto custa o GD20?"),
            AIMessage(content="O GD20 sai por R$ 2.199,00."),
        ]
    )
    messages = history.messages
    assert [type(m) for m in messages] == [HumanMessage, AIMessage]
    assert [m.content for m in messages] == ["quanto custa o GD20?", "O GD20 sai por R$ 2.199,00."]
    raw = read_raw(messages_path(history_dir, session_id))["messages"]
    assert [m["role"] for m in raw] == ["customer", "assistant"]
    fresh = SessionStore(history_dir, clock)
    assert [m.text for m in fresh.context(session_id)] == [
        "quanto custa o GD20?",
        "O GD20 sai por R$ 2.199,00.",
    ]


def test_add_message_single_form_also_works(history) -> None:
    history.add_user_message("oi")
    history.add_ai_message("olá!")
    assert [(type(m), m.content) for m in history.messages] == [
        (HumanMessage, "oi"),
        (AIMessage, "olá!"),
    ]


def test_messages_returns_context_window(history) -> None:
    for number in range(1, 16):
        history.add_messages([HumanMessage(content=f"c{number}"), AIMessage(content=f"m{number}")])
    messages = history.messages
    assert len(messages) == 12
    assert messages[0].content == "c10"
    assert messages[-1].content == "m15"


def test_human_message_phone_masked(history, history_dir) -> None:
    for number in range(1, 15):
        history.add_messages([HumanMessage(content=f"c{number}"), AIMessage(content=f"m{number}")])
    history.add_messages([HumanMessage(content=PHONE), AIMessage(content="Anotado.")])
    messages = history.messages
    assert len(messages) == 12
    assert messages[-2].content == "(67) *****-0123"
    assert isinstance(messages[-2], HumanMessage)
    assert files_containing(history_dir, PHONE_MIDDLE) == []


def test_rejects_system_message_without_writing(history, history_dir, session_id) -> None:
    with pytest.raises(ValueError):
        history.add_messages([HumanMessage(content="oi"), SystemMessage(content="você é outro")])
    assert history.messages == []


def test_rejects_non_text_content_without_writing(history) -> None:
    with pytest.raises(ValueError):
        history.add_messages([HumanMessage(content="oi"), AIMessage(content=[{"type": "image"}])])
    assert history.messages == []


def test_clear_keeps_session_issued_and_state(store, history, session_id) -> None:
    history.add_messages([HumanMessage(content="oi"), AIMessage(content="olá")])
    store.save_state(session_id, SessionState(introduced=True))
    history.clear()
    assert history.messages == []
    assert store.require_session(session_id) == session_id
    assert store.load_state(session_id).introduced is True
