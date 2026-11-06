"""LangChain-compatible history over the session store (PRD §6 F11).

LangChain's own file history does not write atomically and has no message cap, so the project
has its own class. `messages` returns the context window (the latest 12), not the up-to-200 kept
in the file: the pipeline only uses the window, and `SessionStore.recent_messages` gives the
longer list. This is a conscious departure from the usual LangChain semantics (F11 spec §3).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING

from langchain_core.chat_history import BaseChatMessageHistory
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from sustenido_sdr.session.models import MessageRole, StoredMessage

if TYPE_CHECKING:
    from sustenido_sdr.session.store import SessionStore


def _to_langchain(message: StoredMessage) -> BaseMessage:
    if message.role is MessageRole.CUSTOMER:
        return HumanMessage(content=message.text)
    return AIMessage(content=message.text)


def _to_entry(message: BaseMessage) -> tuple[MessageRole, str]:
    # Checked before anything is written, so one bad message rejects the whole batch.
    if isinstance(message, HumanMessage):
        role = MessageRole.CUSTOMER
    elif isinstance(message, AIMessage):
        role = MessageRole.ASSISTANT
    else:
        raise ValueError("Only human and AI messages can be stored in the session history")
    if not isinstance(message.content, str):
        raise ValueError("Only text messages can be stored in the session history")
    return role, message.content


class SessionChatHistory(BaseChatMessageHistory):
    """The history of one session, as the LangChain message-history interface."""

    def __init__(self, store: SessionStore, session_id: str) -> None:
        super().__init__()
        self._store = store
        self._session_id = session_id

    @property
    def messages(self) -> list[BaseMessage]:  # type: ignore[override]
        return [_to_langchain(message) for message in self._store.context(self._session_id)]

    def add_messages(self, messages: Sequence[BaseMessage]) -> None:
        entries = [_to_entry(message) for message in messages]
        if entries:
            self._store.append_messages(self._session_id, entries)

    def clear(self) -> None:
        """Empty the messages; the state and the issued session stay."""
        self._store.clear_messages(self._session_id)
