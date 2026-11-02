"""Value extraction for the validator (F09 spec §6, Formas reconhecidas). Red zone (Regra 2).

The same extractor and the same canonical form run on the reply and on every source text (facts,
labels, extras, the customer message and the fixed-text constants), so "R$ 1.000", "R$ 1 mil" and
"1000 reais" compare equal, and the manual's "7 (sete) dias corridos" approves "7 dias".

The classes are read in a fixed order, and a stretch read by one class is not read again by the
next ones ("18:00 horas" is only a time, "12,5%" only a percentage). Product name stretches that
look like a value ("Bass 4X", products 135 to 138) are masked before the extraction, so a product
name never becomes an installment (PRD §7: product names are not validated).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from decimal import Decimal

from sustenido_sdr.facts import format_brl, format_installments, format_percent
from sustenido_sdr.guardrails.models import ValueKind
from sustenido_sdr.router.models import ORDER_ID_MAX_DIGITS

THOUSAND = Decimal(1000)
# Up to this many fillers between the order cue and the number (same rule as F04).
MAX_ORDER_FILLERS = 3
BUSINESS_DAY_QUALIFIERS = frozenset({"úteis", "uteis", "útil", "util"})

# Stands in for a stretch already read (or masked): not a digit, a letter, a space or a separator,
# so no later pattern reads it, and it still ends the number next to it.
_PLACEHOLDER = "\x00"

_EMAIL_RE = re.compile(r"(?<![\w.%+-])[\w.%+-]+@[\w-]+(?:\.[\w-]+)*\.[^\W\d_]{2,}(?![\w-])")

# A space, a dot, a hyphen, the dashes U+2010 to U+2015 or the minus sign (the F01 logger set).
_SEPARATOR = r"[\s.‐-―−-]?"
# Optional area code (with or without parentheses), the country code only before it; landline of
# 8 digits or mobile of 9 starting with 9; nothing glued to a letter or a digit.
_PHONE_RE = re.compile(
    r"(?<!\w)"
    rf"(?:(?:\+?55{_SEPARATOR})?\(?(?P<area>[1-9][0-9])\)?{_SEPARATOR})?"
    rf"(?P<number>9{_SEPARATOR}[0-9]{{4}}{_SEPARATOR}[0-9]{{4}}|[0-9]{{4}}{_SEPARATOR}[0-9]{{4}})"
    r"(?!\w)"
)

# The year is required: "3/4" is an instrument size, and replies write dates as dd/mm/aaaa.
_DATE_RE = re.compile(
    r"(?<![\d/])(?P<day>[0-9]{1,2})/(?P<month>[0-9]{1,2})/(?P<year>[0-9]{4})(?![\d/])"
)

_HOUR = r"[01]?[0-9]|2[0-3]"
_TIME_RE = re.compile(
    rf"(?<![\d:])(?P<hour>{_HOUR}):(?P<minute>[0-5][0-9])(?![\d:])"
    rf"|(?<!\w)(?P<h_hour>{_HOUR})h(?P<h_minute>[0-5][0-9])?(?!\w)"
)

_PERCENT_RE = re.compile(
    r"(?<![\d,])(?P<number>[0-9]+(?:,[0-9]+)?)(?:\s?%|\s+por\s+cento(?!\w))", re.IGNORECASE
)

_AMOUNT = r"[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{1,2})?|[0-9]+(?:,[0-9]{1,2})?"
_MONEY_RE = re.compile(
    rf"R\$\s*(?P<symbol>{_AMOUNT})(?P<symbol_thousand>\s*mil(?!\w))?"
    rf"|(?<![\w.,])(?P<word>{_AMOUNT})(?P<word_thousand>\s*mil)?\s+reais(?!\w)"
    r"|(?<![\w.,])(?P<cents>[0-9]{1,3}(?:\.[0-9]{3})+,[0-9]{2}|[0-9]+,[0-9]{2})(?![\d,])",
    re.IGNORECASE,
)

_INSTALLMENTS_RE = re.compile(r"(?<!\w)(?P<count>[0-9]{1,2})\s?[xX](?!\w)")

# The manual writes the number in words between parentheses: "7 (sete) dias corridos".
_IN_WORDS = r"\([^\W\d_]+(?:[\s-]+[^\W\d_]+)*\)"
_DEADLINE_RE = re.compile(
    r"(?<![\w.,])(?P<first>[0-9]+)"
    r"(?:\s*(?:a|e|ou|-)\s*(?P<second>[0-9]+))?"
    rf"\s*(?:{_IN_WORDS}\s*)?"
    r"(?P<unit>dias?|horas?)"
    r"(?:\s+(?P<qualifier>úteis|uteis|útil|util|corridos?))?"
    r"(?!\w)",
    re.IGNORECASE,
)

# The same cues and fillers as the F04 extraction (F04 spec §3, decision 9).
_ORDER_CUE = r"(?:(?<!\w)pedidos?(?![^\W\d_])|#|(?<!\w)n[º°]\.?|(?<!\w)n\.\s?º\.?)"
_ORDER_FILLER = r"(?:[:\-#]|n[º°]\.?|n\.\s?º\.?|n[uú]mero(?!\w)|[eé]\s+o(?!\w)|[eé]h?(?!\w))"
_ORDER_RE = re.compile(
    rf"{_ORDER_CUE}(?:\s*{_ORDER_FILLER}){{0,{MAX_ORDER_FILLERS}}}\s*"
    rf"(?P<number>[0-9]{{1,{ORDER_ID_MAX_DIGITS}}})(?!\w)(?![.,][0-9])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FoundValue:
    """One value read in a text: its class, canonical form and where it was read."""

    kind: ValueKind
    canonical: str
    start: int
    end: int


def _email(match: re.Match[str]) -> tuple[str, ...]:
    return (match[0].lower(),)


def _phone(match: re.Match[str]) -> tuple[str, ...]:
    # Digits only, without the country code.
    return ((match["area"] or "") + re.sub(r"[^0-9]", "", match["number"]),)


def _date(match: re.Match[str]) -> tuple[str, ...]:
    return (f"{int(match['day']):02d}/{int(match['month']):02d}/{match['year']}",)


def _time(match: re.Match[str]) -> tuple[str, ...]:
    hour = match["hour"] or match["h_hour"]
    minute = match["minute"] or match["h_minute"] or "00"
    return (f"{int(hour):02d}:{minute}",)


def _percent(match: re.Match[str]) -> tuple[str, ...]:
    return (format_percent(Decimal(match["number"].replace(",", "."))),)


def _money(match: re.Match[str]) -> tuple[str, ...]:
    amount = match["symbol"] or match["word"] or match["cents"]
    value = Decimal(amount.replace(".", "").replace(",", "."))
    if match["symbol_thousand"] or match["word_thousand"]:
        value *= THOUSAND
    return (format_brl(value),)


def _installments(match: re.Match[str]) -> tuple[str, ...]:
    return (format_installments(int(match["count"])),)


def _deadline_text(number: int, unit: str, business_days: bool) -> str:
    singular = number == 1
    text = f"{number} {unit if singular else unit + 's'}"
    if business_days:
        text += " útil" if singular else " úteis"
    return text


def _deadline(match: re.Match[str]) -> tuple[str, ...]:
    # "corridos" leaves the canonical form; "úteis" stays ("10 dias" is not "10 dias úteis").
    unit = match["unit"].lower().rstrip("s")
    business_days = (match["qualifier"] or "").lower() in BUSINESS_DAY_QUALIFIERS
    numbers = [match["first"]] + ([match["second"]] if match["second"] else [])
    return tuple(_deadline_text(int(number), unit, business_days) for number in numbers)


def _order_number(match: re.Match[str]) -> tuple[str, ...]:
    number = int(match["number"])
    return (str(number),) if number >= 1 else ()


_Canonical = Callable[[re.Match[str]], tuple[str, ...]]

# The reading order of the classes (F09 spec §6).
_CLASSES: tuple[tuple[ValueKind, re.Pattern[str], _Canonical], ...] = (
    (ValueKind.EMAIL, _EMAIL_RE, _email),
    (ValueKind.PHONE, _PHONE_RE, _phone),
    (ValueKind.DATE, _DATE_RE, _date),
    (ValueKind.TIME, _TIME_RE, _time),
    (ValueKind.PERCENT, _PERCENT_RE, _percent),
    (ValueKind.MONEY, _MONEY_RE, _money),
    (ValueKind.INSTALLMENTS, _INSTALLMENTS_RE, _installments),
    (ValueKind.DEADLINE, _DEADLINE_RE, _deadline),
    (ValueKind.ORDER_NUMBER, _ORDER_RE, _order_number),
)


def _blank(text: str, spans: Iterable[tuple[int, int]]) -> str:
    """Replace each span with placeholders of the same length, so offsets stay valid."""
    pieces = []
    cursor = 0
    for start, end in spans:
        pieces.append(text[cursor:start])
        pieces.append(_PLACEHOLDER * (end - start))
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def extract_values(text: str, mask: re.Pattern[str] | None = None) -> tuple[FoundValue, ...]:
    """Every value of the text, in text order; `mask` hides stretches before the extraction."""
    working = text if mask is None else _blank(text, (m.span() for m in mask.finditer(text)))
    found: list[FoundValue] = []
    for kind, pattern, canonical in _CLASSES:
        spans = []
        for match in pattern.finditer(working):
            spans.append(match.span())
            found.extend(
                FoundValue(kind, value, match.start(), match.end()) for value in canonical(match)
            )
        working = _blank(working, spans)
    # Stable: the two ends of a deadline range keep their order.
    found.sort(key=lambda value: value.start)
    return tuple(found)


def product_value_fragments(product_names: Iterable[str]) -> tuple[str, ...]:
    """The "previous word + value" stretches of the product names ("Bass 4X")."""
    fragments: dict[str, None] = {}
    for name in product_names:
        for value in extract_values(name):
            previous = name[: value.start].split()
            if previous:
                fragments[f"{previous[-1]} {name[value.start : value.end]}"] = None
    return tuple(fragments)


def _fragment_pattern(fragments: Iterable[str]) -> re.Pattern[str] | None:
    # Case does not matter, and any space may separate the parts.
    alternatives = [
        r"\s+".join(re.escape(part) for part in fragment.split()) for fragment in fragments
    ]
    if not alternatives:
        return None
    return re.compile(rf"(?<!\w)(?:{'|'.join(alternatives)})(?!\w)", re.IGNORECASE)


class ValueExtractor:
    """Extracts the values of a text with the product name stretches of the catalog masked."""

    def __init__(self, product_names: Iterable[str] = ()) -> None:
        self.fragments = product_value_fragments(product_names)
        self._mask = _fragment_pattern(self.fragments)

    def extract(self, text: str) -> tuple[FoundValue, ...]:
        return extract_values(text, self._mask)


def emails_in(text: str) -> tuple[str, ...]:
    """The e-mail addresses of the text, in lowercase (for the privacy filter)."""
    return tuple(_email(match)[0] for match in _EMAIL_RE.finditer(text))


def phones_in(text: str) -> tuple[str, ...]:
    """The digits of each phone in a Brazilian format, without the country code."""
    return tuple(_phone(match)[0] for match in _PHONE_RE.finditer(text))
