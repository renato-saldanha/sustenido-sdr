"""Locks of the session layer (F11 spec §3).

`KeyedLocks` is the single mechanism: one non-reentrant `threading.Lock` per key, dropped from
the registry when nobody holds or awaits it. The file layer uses it for the short I/O lock of
each file; `SessionLocks` uses it for the long turn lock of a session. They only hold inside one
process, so the pilot API runs with a single worker.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager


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
