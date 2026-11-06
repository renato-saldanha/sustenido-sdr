"""Session layer (F11): history, state, per-order attempt counter and locks, all on disk."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.chat_history import SessionChatHistory
from sustenido_sdr.session.errors import (
    HistoryWriteError,
    InvalidMessageError,
    InvalidSessionIdError,
    SessionBusyError,
    SessionError,
    SessionNotFoundError,
)
from sustenido_sdr.session.locks import SESSION_LOCK_TIMEOUT_SECONDS, SessionLocks
from sustenido_sdr.session.models import (
    MessageRole,
    OrderAttempts,
    SessionState,
    StoredMessage,
)
from sustenido_sdr.session.store import SessionStore

if TYPE_CHECKING:
    from sustenido_sdr.clock import Clock
    from sustenido_sdr.config import Settings
    from sustenido_sdr.session.files import JsonFileWriter


def build_session_store(
    settings: Settings, clock: Clock, writer: JsonFileWriter | None = None
) -> SessionStore:
    """The session store over `settings.history_dir`; nothing is written at construction."""
    return SessionStore(settings.history_dir, clock, writer)


def build_order_attempt_store(
    settings: Settings, clock: Clock, writer: JsonFileWriter | None = None
) -> OrderAttemptStore:
    """The per-order attempt counter over `settings.history_dir`; nothing is written yet."""
    return OrderAttemptStore(settings.history_dir, clock, writer)


__all__ = [
    "SESSION_LOCK_TIMEOUT_SECONDS",
    "HistoryWriteError",
    "InvalidMessageError",
    "InvalidSessionIdError",
    "MessageRole",
    "OrderAttemptStore",
    "OrderAttempts",
    "SessionBusyError",
    "SessionChatHistory",
    "SessionError",
    "SessionLocks",
    "SessionNotFoundError",
    "SessionState",
    "SessionStore",
    "StoredMessage",
    "build_order_attempt_store",
    "build_session_store",
]
