"""Whether the store is open now and when it opens again (F08 spec §3, §6).

The weekly rule lives in constants that a test checks against the table of §2 of the manual (the
F03 already checks that table against the PDF at startup). The store is open in the interval
[opening, closing): at the closing minute it is already closed. There is no holiday calendar
(PRD §7): on a weekday holiday the status says "open", every next opening carries the holiday
caveat, and no fact says that a day is a holiday.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta

from sustenido_sdr.facts import Fact, FactKind, format_date, format_time
from sustenido_sdr.store_info.content import make_fact
from sustenido_sdr.store_info.models import StoreStatus

HOURS_SECTION = "2"
OPENING_TIME = time(9, 0)
WEEKDAY_CLOSING_TIME = time(18, 0)
SATURDAY_CLOSING_TIME = time(13, 0)
# Monday to Sunday, in the order of `datetime.weekday()`; `None` is closed all day.
WEEKLY_HOURS: tuple[tuple[time, time] | None, ...] = (
    (OPENING_TIME, WEEKDAY_CLOSING_TIME),
    (OPENING_TIME, WEEKDAY_CLOSING_TIME),
    (OPENING_TIME, WEEKDAY_CLOSING_TIME),
    (OPENING_TIME, WEEKDAY_CLOSING_TIME),
    (OPENING_TIME, WEEKDAY_CLOSING_TIME),
    (OPENING_TIME, SATURDAY_CLOSING_TIME),
    None,
)
WEEKDAY_NAMES = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)

# Labels carry no value: the F09 validator reads them too.
CLOSING_LABEL = "Horário em que a loja fecha hoje"
NEXT_DATE_LABEL = "Data da próxima abertura"
NEXT_TIME_LABEL = "Horário da próxima abertura"


def _next_opening(now: datetime) -> datetime:
    """The first opening after `now`: today only before the opening time, else a later day."""
    day = now.date()
    while True:
        hours = WEEKLY_HOURS[day.weekday()]
        if hours is not None:
            opening = datetime.combine(day, hours[0], tzinfo=now.tzinfo)
            if opening > now:
                return opening
        day += timedelta(days=1)


def _opening_text(opening: datetime) -> str:
    """`segunda-feira, 09/11/2026, às 09:00`: no "today" nor "tomorrow", which go stale."""
    weekday = WEEKDAY_NAMES[opening.weekday()]
    return f"{weekday}, {format_date(opening.date())}, às {format_time(opening.time())}"


def _open_status(now: datetime, closing: time) -> StoreStatus:
    facts: tuple[Fact, ...] = (make_fact(FactKind.TIME, closing, CLOSING_LABEL, HOURS_SECTION),)
    return StoreStatus(
        is_open=True,
        checked_at=now,
        closes_at=closing,
        next_opening=None,
        next_opening_text=None,
        holiday_caveat=False,
        facts=facts,
    )


def _closed_status(now: datetime) -> StoreStatus:
    opening = _next_opening(now)
    facts = (
        make_fact(FactKind.DATE, opening.date(), NEXT_DATE_LABEL, HOURS_SECTION),
        make_fact(FactKind.TIME, opening.time(), NEXT_TIME_LABEL, HOURS_SECTION),
    )
    return StoreStatus(
        is_open=False,
        checked_at=now,
        closes_at=None,
        next_opening=opening,
        next_opening_text=_opening_text(opening),
        # The next opening may fall on a holiday the rule does not know (the F05 caveat).
        holiday_caveat=True,
        facts=facts,
    )


def store_status(now: datetime) -> StoreStatus:
    """The status of the store at `now`, an instant of the application clock (timezone-aware)."""
    hours = WEEKLY_HOURS[now.weekday()]
    if hours is not None:
        opening, closing = hours
        if opening <= now.time() < closing:
            return _open_status(now, closing)
    return _closed_status(now)
