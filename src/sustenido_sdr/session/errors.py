"""Typed errors of the session layer (F11 spec §5).

Messages are in English and never repeat the received session ID: it comes from the outside and
can carry anything, even the digits of a phone (Regras 10, 14). The Portuguese text shown to the
customer belongs to the API (F12).
"""

from __future__ import annotations


class SessionError(Exception):
    """Base of the session errors; `code` is stable and meant for the callers to map."""

    code = "SESSION_ERROR"


class InvalidSessionIdError(SessionError):
    code = "INVALID_SESSION_ID"

    def __init__(self) -> None:
        super().__init__("Session ID has an invalid format.")


class SessionNotFoundError(SessionError):
    code = "SESSION_NOT_FOUND"

    def __init__(self) -> None:
        super().__init__("Session not found.")


class SessionBusyError(SessionError):
    code = "SESSION_BUSY"

    def __init__(self) -> None:
        super().__init__("Session is busy with a previous message.")


class InvalidMessageError(SessionError):
    """A message the store refuses to keep (for example empty text); nothing is written."""

    code = "INVALID_MESSAGE"

    def __init__(self) -> None:
        super().__init__("Message cannot be stored.")


class HistoryWriteError(SessionError):
    code = "HISTORY_WRITE_FAILED"

    def __init__(self, message: str = "Could not write the session history.") -> None:
        super().__init__(message)
