"""Locks of the session layer (F11 spec §3).

`KeyedLocks` is the single mechanism: one non-reentrant `threading.Lock` per key, dropped from
the registry when nobody holds or awaits it. The file layer uses it for the short I/O lock of
each file; `SessionLocks` uses it for the long turn lock of a session. They only hold inside one
process, so the pilot API runs with a single worker.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from sustenido_sdr.session.errors import SessionBusyError

# What is left of the 45 s per-message budget (limites-criticos); callers pass the remainder.
SESSION_LOCK_TIMEOUT_SECONDS = 45.0


class _Entry:
    __slots__ = ("lock", "users")

    def __init__(self) -> None:
        self.lock = threading.Lock()
        # Holder plus waiters; the entry leaves the registry when this reaches zero.
        self.users = 0


class KeyedLocks:
    """A registry of locks by key. Not reentrant: a second `acquire` of a held key waits."""

    def __init__(self) -> None:
        self._mutex = threading.Lock()
        self._entries: dict[str, _Entry] = {}

    def __len__(self) -> int:
        with self._mutex:
            return len(self._entries)

    def users(self, key: str) -> int:
        """How many threads hold or wait for the lock of `key`."""
        with self._mutex:
            entry = self._entries.get(key)
            return 0 if entry is None else entry.users

    def acquire(self, key: str, timeout: float | None = None) -> bool:
        """Take the lock of `key`, waiting up to `timeout` seconds (forever when `None`)."""
        with self._mutex:
            entry = self._entries.get(key)
            if entry is None:
                entry = self._entries[key] = _Entry()
            entry.users += 1
        acquired = entry.lock.acquire(timeout=-1 if timeout is None else max(timeout, 0.0))
        if not acquired:
            with self._mutex:
                self._drop_user(key, entry)
        return acquired

    def release(self, key: str) -> None:
        """Free the lock of `key`; any thread may call it, as a turn can end on another one."""
        with self._mutex:
            entry = self._entries[key]
            entry.lock.release()
            self._drop_user(key, entry)

    def _drop_user(self, key: str, entry: _Entry) -> None:
        entry.users -= 1
        if entry.users == 0:
            del self._entries[key]

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        """The lock of `key` for the duration of a short critical section."""
        self.acquire(key)
        try:
            yield
        finally:
            self.release(key)


class SessionLocks:
    """The turn lock of each session, with a synchronous and an asynchronous way in.

    One instance per process, created by whoever serves the API. A second request for a session
    waits up to `timeout` seconds and then gets `SessionBusyError`. The lock is not reentrant.
    """

    def __init__(self) -> None:
        self._locks = KeyedLocks()

    def __len__(self) -> int:
        """Sessions with a holder or a waiter; idle sessions leave the registry."""
        return len(self._locks)

    def active(self, session_id: str) -> int:
        """Holder plus waiters for one session."""
        return self._locks.users(session_id)

    @contextmanager
    def hold(
        self, session_id: str, timeout: float = SESSION_LOCK_TIMEOUT_SECONDS
    ) -> Iterator[None]:
        if not self._locks.acquire(session_id, timeout):
            raise SessionBusyError
        try:
            yield
        finally:
            self._locks.release(session_id)

    @asynccontextmanager
    async def ahold(
        self, session_id: str, timeout: float = SESSION_LOCK_TIMEOUT_SECONDS
    ) -> AsyncIterator[None]:
        """Same lock as `hold`; the wait runs in a worker thread, so the event loop stays free."""
        acquisition = asyncio.ensure_future(
            asyncio.to_thread(self._locks.acquire, session_id, timeout)
        )
        try:
            # Shielded: a cancelled waiter must not abandon a thread that may still win the lock.
            acquired = await asyncio.shield(acquisition)
        except asyncio.CancelledError:
            acquisition.add_done_callback(lambda done: self._give_back(session_id, done))
            raise
        if not acquired:
            raise SessionBusyError
        try:
            yield
        finally:
            self._locks.release(session_id)

    def _give_back(self, session_id: str, done: asyncio.Future[bool]) -> None:
        """Release a lock won by a waiter that had already been cancelled."""
        if not done.cancelled() and done.exception() is None and done.result():
            self._locks.release(session_id)
