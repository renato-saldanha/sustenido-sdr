"""Whether the store is open now and when it opens again (F08 spec §3, §6).

Contract items SVC-STATUS-01 to SVC-STATUS-04. The weekly rule is written by hand from §2 of the
manual (Monday to Friday 09:00 to 18:00, Saturday 09:00 to 13:00, Sunday and holidays closed);
06/11/2026 is a Friday, 07/11/2026 a Saturday and 09/11/2026 a Monday.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

import pytest

from sustenido_sdr.clock import APP_TZ, FixedClock, build_clock
from sustenido_sdr.config import load_settings
from sustenido_sdr.facts import FactKind
from sustenido_sdr.policies import PolicyManual
from sustenido_sdr.store_info import StoreInfo, StoreInfoTopic, StoreStatus
from tests.unit.store_info.conftest import StubIndex, clock_at

MONDAY_OPENING = "segunda-feira, 09/11/2026, às 09:00"
SATURDAY_OPENING = "sábado, 07/11/2026, às 09:00"


def _status_at(manual: PolicyManual, instant: str) -> StoreStatus:
    return StoreInfo(manual, StubIndex(manual), clock_at(instant)).status()


def _facts(status: StoreStatus) -> list[tuple[FactKind, str, str]]:
    return [(fact.kind, fact.canonical, fact.source) for fact in status.facts]


def test_saturday_after_closing(manual: PolicyManual) -> None:
    status = _status_at(manual, "2026-11-07T14:00")
    assert not status.is_open
    assert status.checked_at == datetime(2026, 11, 7, 14, 0, tzinfo=APP_TZ)
    assert status.closes_at is None
    assert status.next_opening == datetime(2026, 11, 9, 9, 0, tzinfo=APP_TZ)
    assert status.next_opening_text == MONDAY_OPENING
    assert status.holiday_caveat
    assert _facts(status) == [
        (FactKind.DATE, "09/11/2026", "manual §2"),
        (FactKind.TIME, "09:00", "manual §2"),
    ]
    assert [fact.label for fact in status.facts] == [
        "Data da próxima abertura",
        "Horário da próxima abertura",
    ]
    assert not any("é feriado" in f"{fact.canonical} {fact.label}".lower() for fact in status.facts)


def test_friday_at_closing_time_is_closed(manual: PolicyManual) -> None:
    status = _status_at(manual, "2026-11-06T18:00")
    assert not status.is_open
    assert status.next_opening_text == SATURDAY_OPENING
    assert status.holiday_caveat
    assert _facts(status) == [
        (FactKind.DATE, "07/11/2026", "manual §2"),
        (FactKind.TIME, "09:00", "manual §2"),
    ]


def test_saturday_open_until_one_pm(manual: PolicyManual) -> None:
    clock = clock_at("2026-11-07T12:59")
    service = StoreInfo(manual, StubIndex(manual), clock)
    status = service.status()
    assert status.is_open
    assert status.closes_at == time(13, 0)
    assert (status.next_opening, status.next_opening_text) == (None, None)
    assert not status.holiday_caveat
    assert _facts(status) == [(FactKind.TIME, "13:00", "manual §2")]
    assert status.facts[0].label == "Horário em que a loja fecha hoje"
    clock.advance(timedelta(minutes=1))
    later = service.status()
    assert not later.is_open
    assert later.next_opening_text == MONDAY_OPENING


@pytest.mark.parametrize(
    ("instant", "is_open", "next_opening_text", "closes_at"),
    [
        ("2026-11-07T08:59", False, SATURDAY_OPENING, None),
        ("2026-11-08T10:00", False, MONDAY_OPENING, None),
        ("2026-11-09T09:00", True, None, time(18, 0)),
    ],
)
def test_before_opening_and_sunday(
    manual: PolicyManual,
    instant: str,
    is_open: bool,
    next_opening_text: str | None,
    closes_at: time | None,
) -> None:
    status = _status_at(manual, instant)
    assert (status.is_open, status.next_opening_text, status.closes_at) == (
        is_open,
        next_opening_text,
        closes_at,
    )


@pytest.mark.parametrize(
    ("reference_date", "is_open", "next_opening_text", "opening_a_minute_later"),
    [
        ("2026-11-07T14:00", False, MONDAY_OPENING, MONDAY_OPENING),
        ("2026-11-06T18:00", False, SATURDAY_OPENING, SATURDAY_OPENING),
        ("2026-11-07T12:59", True, None, MONDAY_OPENING),
    ],
)
def test_status_uses_reference_date_clock(
    manual: PolicyManual,
    monkeypatch: pytest.MonkeyPatch,
    reference_date: str,
    is_open: bool,
    next_opening_text: str | None,
    opening_a_minute_later: str,
) -> None:
    monkeypatch.setenv("REFERENCE_DATE", reference_date)
    monkeypatch.setenv("LLM_MODE", "fake")
    clock = build_clock(load_settings(env_file=None))
    service = StoreInfo(manual, StubIndex(manual), clock)
    status = service.status()
    assert (status.is_open, status.next_opening_text) == (is_open, next_opening_text)
    assert status.holiday_caveat is not is_open
    assert isinstance(clock, FixedClock)
    clock.advance(timedelta(minutes=1))
    later = service.status()
    assert not later.is_open
    assert later.next_opening_text == opening_a_minute_later


def test_hours_answer_carries_status(manual: PolicyManual) -> None:
    service = StoreInfo(manual, StubIndex(manual), clock_at("2026-11-07T14:00"))
    answer = service.answer("a loja está aberta agora?", StoreInfoTopic.HOURS)
    assert answer.store_status is not None
    assert not answer.store_status.is_open
    assert answer.store_status.next_opening_text == MONDAY_OPENING
    assert answer.store_status.holiday_caveat
    # The status facts come right after the facts of §2.
    assert [(fact.kind, fact.source) for fact in answer.facts] == [
        (FactKind.POLICY, "manual §2"),
        (FactKind.DATE, "manual §2"),
        (FactKind.TIME, "manual §2"),
    ]
    assert [fact.canonical for fact in answer.facts[1:]] == ["09/11/2026", "09:00"]
    assert service.answer("aceitam pix?", StoreInfoTopic.PAYMENT).store_status is None
