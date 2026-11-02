"""The handoff file: `handoffs.jsonl` under the history directory (PRD section 6 F10).

Every change goes through one transaction: take the file lock, read and validate the lines, then
write the whole new content to a temporary file and swap it in with `os.replace`. A reader never
sees a partial line, and a failed write leaves the previous file untouched (.claude/rules/dados.md).
A file with an invalid line is renamed to `.broken-<stamp>` instead of being repaired in place.

Logs here carry file names and counts only: never a line, a summary or a contact (Regras 10, 14).
"""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path

from filelock import FileLock
from pydantic import ValidationError

from sustenido_sdr.clock import APP_TZ, Clock
from sustenido_sdr.handoff.models import HandoffRecord

logger = logging.getLogger(__name__)

HANDOFFS_FILE_NAME = "handoffs.jsonl"
LOCK_FILE_NAME = "handoffs.jsonl.lock"
BROKEN_SUFFIX = ".broken-"
BROKEN_STAMP_FORMAT = "%Y%m%dT%H%M%S"
TEMP_SUFFIX = ".tmp"
LOCK_TIMEOUT_SECONDS = 5.0
FILE_ENCODING = "utf-8"
_PROTOCOL_CITATION_RE = re.compile(r"ENC-[0-9]{8}-[0-9]{4}")

ReplaceFile = Callable[[Path, Path], None]


class HandoffStoreError(Exception):
    """The file could not be locked, read, renamed or written (an I/O or lock failure)."""


class HandoffTransaction:
    """The file content seen under the lock, and the one way to write it back."""

    def __init__(
        self,
        store: HandoffStore,
        records: Sequence[HandoffRecord],
        known_protocols: Sequence[str],
    ) -> None:
        self._store = store
        self.records: tuple[HandoffRecord, ...] = tuple(records)
        # Protocols of the valid records plus the ones cited in lines of a file that had to be
        # renamed: the daily sequence counts them all, so no protocol is ever repeated.
        self.known_protocols: tuple[str, ...] = tuple(known_protocols)

    def commit(self, records: Sequence[HandoffRecord]) -> None:
        """Replace the file with exactly these records, atomically."""
        self._store.write_all(records)


class HandoffStore:
    """Reads and writes `handoffs.jsonl`; one instance per history directory."""

    def __init__(
        self,
        history_dir: Path,
        clock: Clock,
        *,
        lock_timeout_seconds: float = LOCK_TIMEOUT_SECONDS,
        replace_file: ReplaceFile = os.replace,
    ) -> None:
        self._history_dir = Path(history_dir)
        self._clock = clock
        self._lock_timeout_seconds = lock_timeout_seconds
        # Only the tests replace it, to simulate a failed swap.
        self._replace_file = replace_file

    @property
    def path(self) -> Path:
        return self._history_dir / HANDOFFS_FILE_NAME

    @contextmanager
    def transaction(self) -> Iterator[HandoffTransaction]:
        """Create the directory if needed, hold the lock and hand over the validated content.

        Raises `HandoffStoreError` when the directory, the lock or the read fails.
        """
        lock = FileLock(str(self._history_dir / LOCK_FILE_NAME), timeout=self._lock_timeout_seconds)
        try:
            self._history_dir.mkdir(parents=True, exist_ok=True)
            lock.acquire()
        except OSError as error:  # filelock.Timeout is an OSError too
            raise HandoffStoreError(
                f"could not lock the handoff file: {type(error).__name__}"
            ) from error
        try:
            yield self._load()
        finally:
            lock.release()

    def _load(self) -> HandoffTransaction:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return HandoffTransaction(self, (), ())
        except OSError as error:
            raise HandoffStoreError(
                f"could not read the handoff file: {type(error).__name__}"
            ) from error
        records: list[HandoffRecord] = []
        cited: list[str] = []
        invalid_lines = 0
        for line in raw.split(b"\n"):
            if not line.strip():
                continue
            record = _parse_line(line)
            if record is None:
                invalid_lines += 1
                cited.extend(_PROTOCOL_CITATION_RE.findall(line.decode(FILE_ENCODING, "replace")))
            else:
                records.append(record)
        known = [record.protocol for record in records] + cited
        if invalid_lines:
            self._rename_broken(invalid_lines)
            records = []
        return HandoffTransaction(self, records, known)

    def _rename_broken(self, invalid_lines: int) -> None:
        stamp = self._clock.now().astimezone(APP_TZ).strftime(BROKEN_STAMP_FORMAT)
        target = self.path.with_name(f"{HANDOFFS_FILE_NAME}{BROKEN_SUFFIX}{stamp}")
        attempt = 2
        while target.exists():
            target = self.path.with_name(f"{HANDOFFS_FILE_NAME}{BROKEN_SUFFIX}{stamp}-{attempt}")
            attempt += 1
        try:
            self.path.rename(target)
        except OSError as error:
            raise HandoffStoreError(
                f"could not rename the corrupted handoff file: {type(error).__name__}"
            ) from error
        logger.warning(
            "handoff file had %d invalid line(s); renamed to %s and started a new one",
            invalid_lines,
            target.name,
        )

    def write_all(self, records: Sequence[HandoffRecord]) -> None:
        """Write the full content to a temporary file (with fsync) and swap it in."""
        content = "".join(
            json.dumps(record.to_json_dict(), ensure_ascii=False, separators=(",", ":")) + "\n"
            for record in records
        )
        temp_path: Path | None = None
        try:
            descriptor, temp_name = tempfile.mkstemp(
                dir=self._history_dir, prefix=f"{HANDOFFS_FILE_NAME}.", suffix=TEMP_SUFFIX
            )
            temp_path = Path(temp_name)
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content.encode(FILE_ENCODING))
                handle.flush()
                os.fsync(handle.fileno())
            self._replace_file(temp_path, self.path)
        except OSError as error:
            raise HandoffStoreError(
                f"could not write the handoff file: {type(error).__name__}"
            ) from error
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)


def _parse_line(line: bytes) -> HandoffRecord | None:
    """The record on this line, or None when it is not JSON, not an object or off the schema."""
    try:
        data = json.loads(line.decode(FILE_ENCODING))
    except (ValueError, RecursionError):  # JSON and UTF-8 decode errors are ValueErrors
        return None
    if not isinstance(data, dict):
        return None
    try:
        return HandoffRecord.model_validate(data)
    except ValidationError:
        return None
