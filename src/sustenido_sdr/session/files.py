"""JSON files on disk: atomic write, three-way read, quarantine and short I/O locks (F11 spec §3).

A partial file never takes the final name: the writer fills a temporary file next to it, syncs it
and renames it over the final one. Reads tell an absent file from a readable one and from an
unreadable one, so the caller decides what to do with each (Regra 9: unreadable is "not verified").
"""

from __future__ import annotations

import json
import logging
import os
import secrets
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol

from sustenido_sdr.clock import Clock
from sustenido_sdr.session.locks import KeyedLocks

logger = logging.getLogger(__name__)

REPLACE_RETRY_ATTEMPTS = 3
REPLACE_RETRY_DELAY_SECONDS = 0.05
QUARANTINE_TIMESTAMP_FORMAT = "%Y%m%dT%H%M%S"
TEMP_SUFFIX = ".tmp-"

_IO_LOCKS = KeyedLocks()


class JsonFileWriter(Protocol):
    """Writes one JSON document to a path; raises `OSError` when it cannot."""

    def write_json(self, path: Path, payload: object) -> None: ...


class AtomicJsonWriter:
    """Temporary file, `fsync`, then `os.replace`: the previous file survives any failure."""

    def __init__(self, sleep: Callable[[float], None] = time.sleep) -> None:
        # `sleep` is injected so the retry test does not wait for real.
        self._sleep = sleep

    def write_json(self, path: Path, payload: object) -> None:
        data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(f"{path.name}{TEMP_SUFFIX}{secrets.token_hex(4)}")
        try:
            with temp.open("wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            self._replace(temp, path)
        except OSError:
            _discard(temp)
            raise

    def _replace(self, temp: Path, path: Path) -> None:
        # On Windows the rename fails with a sharing violation when an antivirus or indexer has
        # the target open for a moment; waiting a little is enough.
        for attempt in range(1, REPLACE_RETRY_ATTEMPTS + 1):
            try:
                os.replace(temp, path)
            except PermissionError:
                if attempt == REPLACE_RETRY_ATTEMPTS:
                    raise
                self._sleep(REPLACE_RETRY_DELAY_SECONDS)
            else:
                return


def _discard(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove temporary file %s", path.name)


class FileState(StrEnum):
    ABSENT = "absent"
    READABLE = "readable"
    UNREADABLE = "unreadable"


@dataclass(frozen=True)
class JsonRead:
    state: FileState
    data: object = None


def read_json(path: Path) -> JsonRead:
    """Absent, readable (valid JSON in UTF-8) or unreadable. Other `OSError`s propagate."""
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return JsonRead(FileState.ABSENT)
    try:
        return JsonRead(FileState.READABLE, json.loads(raw.decode("utf-8")))
    except ValueError:  # includes UnicodeDecodeError and JSONDecodeError
        return JsonRead(FileState.UNREADABLE)


def quarantine(path: Path, clock: Clock) -> Path:
    """Rename an unreadable file to `<name>.broken-<timestamp>` (`-1`, `-2`... if it exists).

    The timestamp comes from the application clock. Only names are logged, never contents.
    """
    stamp = clock.now().strftime(QUARANTINE_TIMESTAMP_FORMAT)
    target = path.with_name(f"{path.name}.broken-{stamp}")
    suffix = 0
    while target.exists():
        suffix += 1
        target = path.with_name(f"{path.name}.broken-{stamp}-{suffix}")
    os.replace(path, target)
    logger.warning("Unreadable history file %s quarantined as %s", path.name, target.name)
    return target


@contextmanager
def file_lock(path: Path) -> Iterator[None]:
    """The short I/O lock of one file, held only while it is read or written.

    On Windows `os.replace` fails when a reader in the same process has the file open; the lock
    also keeps a read-modify-write of a shared file consistent. The key is the normalized path,
    so two stores over the same directory share it.
    """
    with _IO_LOCKS.hold(os.path.normcase(os.path.abspath(path))):
        yield
