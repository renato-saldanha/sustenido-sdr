"""Application clock: REFERENCE_DATE, Campo Grande system time, test clock (SVC-CLOCK-*)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from sustenido_sdr.clock import FixedClock, SystemClock, build_clock
from sustenido_sdr.config import load_settings

CAMPO_GRANDE = ZoneInfo("America/Campo_Grande")
MAX_SYSTEM_DRIFT = timedelta(seconds=2)


def _clock(monkeypatch: pytest.MonkeyPatch, reference_date: str | None = None):
    monkeypatch.setenv("LLM_MODE", "fake")
    if reference_date is not None:
        monkeypatch.setenv("REFERENCE_DATE", reference_date)
    return build_clock(load_settings(env_file=None))


def test_reference_date_only_is_ten_am(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _clock(monkeypatch, "2026-10-31")
    first, second = clock.now(), clock.now()
    assert first == datetime(2026, 10, 31, 10, 0, tzinfo=CAMPO_GRANDE)
    assert first.tzinfo.key == "America/Campo_Grande"
    assert first.utcoffset() == timedelta(hours=-4)
    assert first == second


def test_reference_datetime_is_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _clock(monkeypatch, "2026-11-07T14:00")
    assert clock.now() == datetime(2026, 11, 7, 14, 0, tzinfo=CAMPO_GRANDE)
    assert (clock.now().hour, clock.now().minute) == (14, 0)


def test_system_clock_is_campo_grande_aware(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = _clock(monkeypatch)
    assert isinstance(clock, SystemClock)
    now = clock.now()
    assert now.tzinfo.key == "America/Campo_Grande"
    assert now.utcoffset() == timedelta(hours=-4)
    assert abs(now - datetime.now(UTC)) <= MAX_SYSTEM_DRIFT


def test_fixed_clock_advance() -> None:
    start = datetime(2026, 10, 31, 10, 0, tzinfo=CAMPO_GRANDE)
    clock = FixedClock(start)
    clock.advance(timedelta(minutes=31))
    assert clock.now() == datetime(2026, 10, 31, 10, 31, tzinfo=CAMPO_GRANDE)
    assert clock.now().tzinfo.key == "America/Campo_Grande"


def test_fixed_clock_converts_to_campo_grande() -> None:
    clock = FixedClock(datetime(2026, 10, 31, 14, 0, tzinfo=UTC))
    assert clock.now() == datetime(2026, 10, 31, 10, 0, tzinfo=CAMPO_GRANDE)
    assert clock.now().tzinfo.key == "America/Campo_Grande"


def test_fixed_clock_rejects_naive_instant() -> None:
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 10, 31, 10, 0))
