"""Single application clock (PRD §6 F01): America/Campo_Grande, or frozen at REFERENCE_DATE.

Every date and time in the application comes from a `Clock`; `datetime.now()` scattered
through the code is not allowed (.claude/rules/arquitetura.md).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import UTC, datetime, time, timedelta
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

if TYPE_CHECKING:
    from sustenido_sdr.config import Settings

APP_TIMEZONE_NAME = "America/Campo_Grande"
# `tzdata` is a runtime dependency: Windows has no timezone database of its own.
APP_TZ = ZoneInfo(APP_TIMEZONE_NAME)
# A REFERENCE_DATE with only the date means this time of day (PRD §6 F01).
REFERENCE_DEFAULT_TIME = time(10, 0)


class Clock(ABC):
    """Source of the current instant, always timezone-aware in America/Campo_Grande."""

    @abstractmethod
    def now(self) -> datetime:
        """Return the current instant."""


class SystemClock(Clock):
    """The machine clock, expressed in America/Campo_Grande."""

    def now(self) -> datetime:
        return datetime.now(APP_TZ)


class FixedClock(Clock):
    """A clock that stays at one instant until told to move (REFERENCE_DATE and tests)."""

    def __init__(self, instant: datetime) -> None:
        if instant.tzinfo is None or instant.utcoffset() is None:
            raise ValueError("FixedClock needs a timezone-aware instant")
        self._instant = instant.astimezone(APP_TZ)

    def now(self) -> datetime:
        return self._instant

    def advance(self, delta: timedelta) -> None:
        """Move the clock forward (or back, with a negative delta) by elapsed time."""
        # Arithmetic in UTC keeps elapsed time exact even across offset changes.
        self._instant = (self._instant.astimezone(UTC) + delta).astimezone(APP_TZ)


def build_clock(settings: Settings) -> Clock:
    """The application clock: frozen at REFERENCE_DATE when it is set, else the system clock."""
    if settings.reference_date is not None:
        return FixedClock(settings.reference_date)
    return SystemClock()
