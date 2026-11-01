"""Fact contract (PRD §6 F01): every value a handler passes to the writer.

A `Fact` carries the type, the exact value, a readable label and its source. Its canonical
form is the only spelling the writer may use, and `allowed_values` is what the F09
validator checks the answer against (Regra 2). No `locale`: it is unreliable on Windows.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, time
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator

CENT = Decimal("0.01")
CURRENCY_PREFIX = "R$ "
THOUSANDS_SEPARATOR = "."
DECIMAL_SEPARATOR = ","

NonEmptyText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class FactKind(StrEnum):
    PRICE = "price"
    STOCK = "stock"
    PROMOTION = "promotion"
    DEADLINE = "deadline"
    PERCENT = "percent"
    DATE = "date"
    TIME = "time"
    CONTACT = "contact"
    ORDER_STATUS = "order_status"
    TRACKING = "tracking"
    NAME = "name"
    POLICY = "policy"
    PROTOCOL = "protocol"
    # Not in the PRD list: the PRD's own allowed-value example `12x` needs it (F01 spec §3).
    INSTALLMENTS = "installments"


DECIMAL_KINDS = frozenset({FactKind.PRICE, FactKind.PERCENT})
STRUCTURED_KINDS = DECIMAL_KINDS | {FactKind.INSTALLMENTS, FactKind.DATE, FactKind.TIME}
TEXT_KINDS = frozenset(FactKind) - STRUCTURED_KINDS


def _require_decimal(value: object) -> Decimal:
    # Money and percentages never go through float (Regra 4).
    if not isinstance(value, Decimal):
        raise TypeError("expected a Decimal, never a float")
    return value


def normalize_text(text: str) -> str:
    """Trim the ends and collapse inner whitespace."""
    return " ".join(text.split())


def format_brl(amount: Decimal) -> str:
    """`Decimal("2199")` -> `R$ 2.199,00`, rounded half up to the cent."""
    cents = _require_decimal(amount).quantize(CENT, rounding=ROUND_HALF_UP)
    sign = "-" if cents < 0 else ""
    integer, _, fraction = f"{abs(cents):f}".partition(".")
    grouped = f"{int(integer):,}".replace(",", THOUSANDS_SEPARATOR)
    return f"{sign}{CURRENCY_PREFIX}{grouped}{DECIMAL_SEPARATOR}{fraction}"


def format_percent(value: Decimal) -> str:
    """`Decimal("20")` -> `20%`; `Decimal("12.5")` -> `12,5%`."""
    text = format(_require_decimal(value).normalize(), "f")
    return text.replace(".", DECIMAL_SEPARATOR) + "%"


def format_installments(count: int) -> str:
    """`12` -> `12x`."""
    return f"{count}x"


def format_date(value: date) -> str:
    """`date(2026, 2, 28)` -> `28/02/2026`."""
    return f"{value.day:02d}/{value.month:02d}/{value.year:04d}"


def format_time(value: time) -> str:
    """`time(9, 0)` -> `09:00`."""
    return f"{value.hour:02d}:{value.minute:02d}"


def _check_value(kind: FactKind, value: object) -> None:
    # Messages name the expected type only: the value may be personal data (a first name).
    if kind in DECIMAL_KINDS:
        if not isinstance(value, Decimal) or not value.is_finite() or value < 0:
            raise ValueError(f"{kind} fact needs a finite Decimal >= 0 (float is refused)")
    elif kind is FactKind.INSTALLMENTS:
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ValueError("installments fact needs an int >= 1")
    elif kind is FactKind.DATE:
        if isinstance(value, datetime) or not isinstance(value, date):
            raise ValueError("date fact needs a date (not a datetime)")
    elif kind is FactKind.TIME:
        if not isinstance(value, time):
            raise ValueError("time fact needs a time")
    elif not isinstance(value, str) or not normalize_text(value):
        raise ValueError(f"{kind} fact needs a non-empty str")


def canonical_form(kind: FactKind, value: Any) -> str:
    """The canonical spelling of a value already validated for its kind."""
    if kind is FactKind.PRICE:
        return format_brl(value)
    if kind is FactKind.PERCENT:
        return format_percent(value)
    if kind is FactKind.INSTALLMENTS:
        return format_installments(value)
    if kind is FactKind.DATE:
        return format_date(value)
    if kind is FactKind.TIME:
        return format_time(value)
    return normalize_text(value)


class Fact(BaseModel):
    """One verified value: kind, exact value, label and source. Immutable."""

    model_config = ConfigDict(frozen=True)

    kind: FactKind
    # `Any` on purpose: pydantic coercion would quietly turn a float into a Decimal, and the
    # per-kind check below must see the original object.
    value: Any
    label: NonEmptyText
    source: NonEmptyText

    @model_validator(mode="after")
    def _value_matches_kind(self) -> Fact:
        _check_value(self.kind, self.value)
        return self

    @property
    def canonical(self) -> str:
        return canonical_form(self.kind, self.value)


def allowed_values(facts: Iterable[Fact], extra: Iterable[str] = ()) -> frozenset[str]:
    """Canonical forms of the facts plus the extras, normalized like the text kinds."""
    values = {fact.canonical for fact in facts}
    for item in extra:
        if not isinstance(item, str):
            raise TypeError("extra allowed values must be str")
        normalized = normalize_text(item)
        if normalized:
            values.add(normalized)
    return frozenset(values)
