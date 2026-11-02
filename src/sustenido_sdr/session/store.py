"""Session store: messages and state on disk, read from disk on every call (F11 spec §3, §5).

Layout under the history directory: `sessions/<id>.json` (messages) and
`sessions/<id>.state.json` (state). There is no cache: a write that fails must not leave a
customer "verified" only in memory, and a restart must lose nothing (Regra 9).

Lock order, to stay deadlock-free: the messages file lock, then the state file lock; no path
takes them the other way round. Callers that read, change and save the state hold the session's
turn lock (`SessionLocks`).
"""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from sustenido_sdr.clock import Clock
from sustenido_sdr.logging import mask_phone
from sustenido_sdr.session.chat_history import SessionChatHistory
from sustenido_sdr.session.errors import (
    HistoryWriteError,
    InvalidMessageError,
    InvalidSessionIdError,
    SessionNotFoundError,
)
from sustenido_sdr.session.files import (
    AtomicJsonWriter,
    FileState,
    JsonFileWriter,
    file_lock,
    quarantine,
    read_json,
)
from sustenido_sdr.session.ids import has_issued_shape, is_well_formed, new_session_id
from sustenido_sdr.session.models import (
    MessageRole,
    MessagesFile,
    SessionState,
    StoredMessage,
)

logger = logging.getLogger(__name__)

SESSIONS_DIRNAME = "sessions"
CONTEXT_WINDOW_MESSAGES = 12
HISTORY_MAX_MESSAGES = 200
SESSION_ID_CREATION_ATTEMPTS = 5


class SessionStore:
    """Creates sessions and reads and writes their messages and state."""

    def __init__(
        self, history_dir: Path, clock: Clock, writer: JsonFileWriter | None = None
    ) -> None:
        self._sessions_dir = Path(history_dir) / SESSIONS_DIRNAME
        self._clock = clock
        self._writer: JsonFileWriter = writer if writer is not None else AtomicJsonWriter()

    # -- sessions ---------------------------------------------------------------------------

    def create_session(self) -> str:
        """Issue an ID, write the default state and then the empty messages file.

        The session exists only after the second write, so a failure never leaves a usable ID.
        """
        created_at = self._clock.now()
        for _ in range(SESSION_ID_CREATION_ATTEMPTS):
            session_id = new_session_id()
            state_path = self._state_path(session_id)
            messages_path = self._messages_path(session_id)
            if messages_path.exists() or state_path.exists():
                continue
            self._write(state_path, SessionState().to_payload())
            empty = MessagesFile(session_id=session_id, created_at=created_at, messages=[])
            try:
                self._write(messages_path, empty.to_payload())
            except HistoryWriteError:
                self._discard(state_path)
                raise
            return session_id
        raise HistoryWriteError("Could not find a free session ID.")

    def require_session(self, session_id: str) -> str:
        """The ID, if it is well formed and was issued by this server; reads only.

        A malformed ID is `InvalidSessionIdError`. A well formed one that does not have the shape
        of an issued ID, or has no messages file, is `SessionNotFoundError`. The shape comes first
        so that `K3F9A2X7QM` never finds `k3f9a2x7qm.json` on a case-insensitive file system.
        """
        if not is_well_formed(session_id):
            raise InvalidSessionIdError
        if not has_issued_shape(session_id) or not self._messages_path(session_id).is_file():
            raise SessionNotFoundError
        return session_id

    def chat_history(self, session_id: str) -> SessionChatHistory:
        return SessionChatHistory(self, self.require_session(session_id))

    # -- messages ---------------------------------------------------------------------------

    def context(self, session_id: str) -> list[StoredMessage]:
        """The latest `CONTEXT_WINDOW_MESSAGES` messages, oldest first."""
        return self._messages(session_id)[-CONTEXT_WINDOW_MESSAGES:]

    def recent_messages(self, session_id: str, limit: int) -> list[StoredMessage]:
        """The latest `limit` messages (1 to the file cap), oldest first."""
        self.require_session(session_id)
        if not 1 <= limit <= HISTORY_MAX_MESSAGES:
            raise ValueError(f"limit must be between 1 and {HISTORY_MAX_MESSAGES}")
        return self._messages(session_id)[-limit:]

    def append_turn(
        self,
        session_id: str,
        customer_text: str,
        assistant_text: str,
        *,
        intents: Sequence[str] = (),
        sources: Sequence[str] = (),
    ) -> None:
        """Write the customer's and the assistant's messages in one write: both or neither."""
        at = self._clock.now()
        self._append(
            session_id,
            [
                self._message(MessageRole.CUSTOMER, customer_text, at),
                self._message(
                    MessageRole.ASSISTANT,
                    assistant_text,
                    at,
                    intents=list(intents) or None,
                    sources=list(sources) or None,
                ),
            ],
        )

    def append_messages(
        self, session_id: str, entries: Iterable[tuple[MessageRole | str, str]]
    ) -> None:
        """Same rules as `append_turn`, for (role, text) pairs from the LangChain interface."""
        at = self._clock.now()
        messages = [self._message(MessageRole(role), text, at) for role, text in entries]
        self._append(session_id, messages)

    def clear_messages(self, session_id: str) -> None:
        """Empty the messages; the state and the issued session stay."""
        self.require_session(session_id)
        path = self._messages_path(session_id)
        with file_lock(path):
            current = self._read_messages_locked(session_id)
            self._write_locked(path, current.model_copy(update={"messages": []}).to_payload())

    # -- state ------------------------------------------------------------------------------

    def load_state(self, session_id: str) -> SessionState:
        """The state on disk. An unreadable file is quarantined and becomes the default state."""
        self.require_session(session_id)
        with file_lock(self._state_path(session_id)):
            return self._read_state_locked(session_id)

    def save_state(self, session_id: str, state: SessionState) -> SessionState:
        """Replace the state on disk and return what was written.

        On failure the previous state stays on disk and is what the next read returns.
        """
        self.require_session(session_id)
        validated = SessionState.model_validate(state.model_dump())
        self._write(self._state_path(session_id), validated.to_payload())
        return validated

    # -- internals --------------------------------------------------------------------------

    def _messages_path(self, session_id: str) -> Path:
        return self._sessions_dir / f"{session_id}.json"

    def _state_path(self, session_id: str) -> Path:
        return self._sessions_dir / f"{session_id}.state.json"

    @staticmethod
    def _message(
        role: MessageRole,
        text: str,
        at: datetime,
        *,
        intents: list[str] | None = None,
        sources: list[str] | None = None,
    ) -> StoredMessage:
        # The customer's phone is masked again here, in case F04's mask was bypassed (Regra 10).
        stored_text = mask_phone(text) if role is MessageRole.CUSTOMER else text
        message: StoredMessage | None = None
        with contextlib.suppress(ValidationError):
            message = StoredMessage(
                role=role, text=stored_text, at=at, intents=intents, sources=sources
            )
        if message is None:
            # Raised outside the `except`, so the validation error (it may hold the text) is
            # neither the cause nor the context (Regras 10, 14).
            raise InvalidMessageError
        return message

    def _messages(self, session_id: str) -> list[StoredMessage]:
        self.require_session(session_id)
        with file_lock(self._messages_path(session_id)):
            return list(self._read_messages_locked(session_id).messages)

    def _append(self, session_id: str, new: list[StoredMessage]) -> None:
        self.require_session(session_id)
        path = self._messages_path(session_id)
        with file_lock(path):
            current = self._read_messages_locked(session_id)
            kept = [*current.messages, *new][-HISTORY_MAX_MESSAGES:]
            updated = current.model_copy(update={"messages": kept})
            self._write_locked(path, updated.to_payload())

    def _read_messages_locked(self, session_id: str) -> MessagesFile:
        """Read the messages file (its lock is held); restart the session if it is unreadable."""
        read = read_json(self._messages_path(session_id))
        if read.state is FileState.ABSENT:
            raise SessionNotFoundError
        if read.state is FileState.READABLE:
            try:
                parsed = MessagesFile.model_validate(read.data)
            except ValidationError:
                parsed = None
            if parsed is not None and parsed.session_id == session_id:
                return parsed
        return self._restart_messages_locked(session_id)

    def _restart_messages_locked(self, session_id: str) -> MessagesFile:
        """Quarantine the unreadable messages file and start the session with an empty one.

        The verification is cleared on disk first: if that cannot be done, nothing else happens
        and the customer is not left verified next to a history that was lost (Regra 9).
        """
        path = self._messages_path(session_id)
        self._clear_verification(session_id)
        self._quarantine(path)
        fresh = MessagesFile(session_id=session_id, created_at=self._clock.now(), messages=[])
        try:
            self._write_locked(path, fresh.to_payload())
        except HistoryWriteError:
            # Fail closed: with no messages file the session is "not found" and the customer
            # starts another one. The write failure was already logged.
            raise SessionNotFoundError from None
        return fresh

    def _clear_verification(self, session_id: str) -> None:
        path = self._state_path(session_id)
        with file_lock(path):
            state = self._read_state_locked(session_id)
            cleared = SessionState.model_validate(
                state.model_dump()
                | {
                    "verified_customer_id": None,
                    "verified_at": None,
                    "pending_order_id": None,
                    "pending_order_at": None,
                }
            )
            if cleared != state:
                self._write_locked(path, cleared.to_payload())

    def _read_state_locked(self, session_id: str) -> SessionState:
        """Read the state file (its lock is held); an unreadable one becomes the default state."""
        path = self._state_path(session_id)
        read = read_json(path)
        if read.state is FileState.ABSENT:
            return SessionState()
        if read.state is FileState.READABLE:
            try:
                return SessionState.model_validate(read.data)
            except ValidationError:
                pass
        self._quarantine(path)
        default = SessionState()
        # The default is "not verified", so returning it is safe even if the write fails (logged).
        with contextlib.suppress(HistoryWriteError):
            self._write_locked(path, default.to_payload())
        return default

    def _quarantine(self, path: Path) -> None:
        try:
            quarantine(path, self._clock)
        except OSError as error:
            logger.error(
                "Could not quarantine history file %s (%s)",
                path.name,
                type(error).__name__,
                exc_info=error,
            )
            raise HistoryWriteError from error

    def _write(self, path: Path, payload: dict[str, Any]) -> None:
        with file_lock(path):
            self._write_locked(path, payload)

    def _write_locked(self, path: Path, payload: dict[str, Any]) -> None:
        try:
            self._writer.write_json(path, payload)
        except OSError as error:
            # Only the error type and the file name are logged, never the content (Regra 14).
            logger.error(
                "Could not write history file %s (%s)",
                path.name,
                type(error).__name__,
                exc_info=error,
            )
            raise HistoryWriteError from error

    def _discard(self, path: Path) -> None:
        with file_lock(path):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove history file %s", path.name)
