"""Wrong-attempt counter per order, shared by every session (F11 spec §3, §6; Regra 9).

The store only counts and dates: the block after 3 wrong phones and its 30-minute window belong
to F07, which reads the clock and decides. An unreadable file is quarantined, the call reports
`unreadable=True` (F07 denies level 2 in that turn) and the count restarts from zero; that
restart is a proposal for the owner to review (F11 spec §3).
"""

from __future__ import annotations

import logging
from pathlib import Path

from pydantic import ValidationError

from sustenido_sdr.clock import Clock
from sustenido_sdr.session.errors import HistoryWriteError
from sustenido_sdr.session.files import (
    AtomicJsonWriter,
    FileState,
    JsonFileWriter,
    file_lock,
    quarantine,
    read_json,
)
from sustenido_sdr.session.models import OrderAttemptRecord, OrderAttempts, OrderAttemptsFile

logger = logging.getLogger(__name__)

ORDER_ATTEMPTS_FILENAME = "order_attempts.json"


class OrderAttemptStore:
    """Reads, increments and resets the wrong-attempt counter of each order."""

    def __init__(
        self, history_dir: Path, clock: Clock, writer: JsonFileWriter | None = None
    ) -> None:
        self._path = Path(history_dir) / ORDER_ATTEMPTS_FILENAME
        self._clock = clock
        self._writer: JsonFileWriter = writer if writer is not None else AtomicJsonWriter()

    def get(self, order_id: int) -> OrderAttempts:
        """The wrong attempts of an order, and the time of the last one."""
        key = self._key(order_id)
        with file_lock(self._path):
            counters, unreadable = self._read_locked()
        return self._report(order_id, counters, key, unreadable)

    def record_wrong(self, order_id: int) -> OrderAttempts:
        """Add one wrong attempt, atomically across sessions; returns the value written.

        On a write failure the previous value stays on disk.
        """
        key = self._key(order_id)
        with file_lock(self._path):
            counters, unreadable = self._read_locked()
            previous = counters.orders.get(key)
            record = OrderAttemptRecord(
                wrong_attempts=1 if previous is None else previous.wrong_attempts + 1,
                last_wrong_at=self._clock.now(),
            )
            updated = OrderAttemptsFile(orders={**counters.orders, key: record})
            self._write_locked(updated)
        return self._report(order_id, updated, key, unreadable)

    def reset(self, order_id: int) -> None:
        """Drop the counter of one order; the others stay."""
        key = self._key(order_id)
        with file_lock(self._path):
            counters, _ = self._read_locked()
            if key not in counters.orders:
                return
            remaining = {other: rec for other, rec in counters.orders.items() if other != key}
            self._write_locked(OrderAttemptsFile(orders=remaining))

    @staticmethod
    def _key(order_id: int) -> str:
        if order_id < 1:
            raise ValueError("order_id must be a positive integer")
        return str(order_id)

    @staticmethod
    def _report(
        order_id: int, counters: OrderAttemptsFile, key: str, unreadable: bool
    ) -> OrderAttempts:
        record = counters.orders.get(key)
        if record is None:
            return OrderAttempts(order_id=order_id, unreadable=unreadable)
        return OrderAttempts(
            order_id=order_id,
            wrong_attempts=record.wrong_attempts,
            last_wrong_at=record.last_wrong_at,
            unreadable=unreadable,
        )

    def _read_locked(self) -> tuple[OrderAttemptsFile, bool]:
        """The counters (the file lock is held) and whether the file had to be quarantined."""
        read = read_json(self._path)
        if read.state is FileState.ABSENT:
            return OrderAttemptsFile(), False
        if read.state is FileState.READABLE:
            try:
                return OrderAttemptsFile.model_validate(read.data), False
            except ValidationError:
                pass
        try:
            quarantine(self._path, self._clock)
        except OSError as error:
            logger.error(
                "Could not quarantine history file %s (%s)",
                self._path.name,
                type(error).__name__,
                exc_info=error,
            )
            raise HistoryWriteError from error
        return OrderAttemptsFile(), True

    def _write_locked(self, counters: OrderAttemptsFile) -> None:
        try:
            self._writer.write_json(self._path, counters.to_payload())
        except OSError as error:
            logger.error(
                "Could not write history file %s (%s)",
                self._path.name,
                type(error).__name__,
                exc_info=error,
            )
            raise HistoryWriteError from error
