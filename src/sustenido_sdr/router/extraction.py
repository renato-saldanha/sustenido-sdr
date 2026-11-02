"""Deterministic extraction of the order number and the phone, and the phone mask.

Red zone (zonas-vermelhas.md; Regras 10, 11, 14, 20): the order number and the phone come from
these rules, never from the model, and the mask runs before any model call. The mask has its own
pattern, separate from the logger's `mask_phone` heuristic: it replaces exactly what this module
recognizes as a phone, so what goes to the model is what was extracted (F04 spec §3). Formats
and limits: F04 spec §6.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from sustenido_sdr.router.models import ORDER_ID_MAX_DIGITS, Awaiting, PhoneNumber

# A space, a dot or a dash. Besides the ASCII hyphen: U+2010..U+2015 (hyphens and dashes that
# phone keyboards autocorrect "--" into) and U+2212 (minus sign), the same set the F01 logger
# treats, or a pasted number would go through whole.
_SEPARATOR = r"[\s.‐-―−-]?"
# Mobile: 9 digits starting with 9, the first 9 may be separated. Landline: 8 digits starting
# with 2 to 5, recognized only with an area code (8 loose digits look like other numbers).
_MOBILE = rf"9{_SEPARATOR}[0-9]{{4}}{_SEPARATOR}[0-9]{{4}}"
_LANDLINE = rf"[2-5][0-9]{{3}}{_SEPARATOR}[0-9]{{4}}"
# The country code (+55 or 55) is accepted only before an area code: "55 99789-0123" is the
# area code 55 (Rio Grande do Sul), not Brazil. A literal "+55" may come before a bare mobile.
_PHONE_RE = re.compile(
    r"(?<!\w)(?:"
    rf"(?:\+?55{_SEPARATOR})?\(?(?P<area>[1-9][1-9])\)?{_SEPARATOR}(?P<local>{_MOBILE}|{_LANDLINE})"
    rf"|(?:\+55{_SEPARATOR})?(?P<bare>{_MOBILE})"
    r")(?!\w)"
)

# Safety net (second pass, Regras 10 and 11): whatever the expressions above do not recognize,
# a run of MIN_LONG_DIGIT_RUN or more digits is hidden. Separators between digits are counted
# (space, hyphens and dashes, dot, slash, underscore, parentheses; up to MAX_NET_SEPARATORS in a
# row, so " - " fits), and `\d` also matches full-width and other Unicode digits. It hides, it
# never extracts: the value is not a phone entity. Nothing legitimate reaches 9 digits: an order
# number has up to 6, a tracking code 7, a price a few thousand.
MIN_LONG_DIGIT_RUN = 9
MAX_NET_SEPARATORS = 3
_NET_SEPARATOR = r"[\s.\-_/()‐-―−]"
_DIGIT_RUN_RE = re.compile(rf"\d(?:{_NET_SEPARATOR}{{0,{MAX_NET_SEPARATORS}}}\d)*")
_HIDDEN_DIGITS = "*********"

# Order number cues and fillers (F04 spec §6, decision 9). Accents and case do not matter.
_CUE = r"(?:(?<!\w)pedidos?(?![^\W\d_])|#|(?<!\w)n[º°]\.?|(?<!\w)n\.\s?º\.?)"
_FILLER = r"(?:[:\-#]|n[º°]\.?|n\.\s?º\.?|n[uú]mero(?!\w)|[eé]\s+o(?!\w)|[eé]h?(?!\w))"
MAX_FILLERS = 3
_ORDER_RE = re.compile(
    rf"{_CUE}(?:\s*{_FILLER}){{0,{MAX_FILLERS}}}\s*"
    rf"(?P<number>[0-9]{{1,{ORDER_ID_MAX_DIGITS}}})(?!\w)(?![.,][0-9])",
    re.IGNORECASE,
)
_ONLY_PUNCTUATION = re.compile(r"[\s.,!?:;#-]*")
_ISOLATED_NUMBER = re.compile(
    rf"[\s.,!?:;#-]*(?P<number>[0-9]{{1,{ORDER_ID_MAX_DIGITS}}})[\s.,!?:;#-]*"
)
# Stands in for a recognized phone while the order number is searched: no digit survives.
_PHONE_PLACEHOLDER = "￼"


@dataclass(frozen=True)
class Extraction:
    """What the rules found in one customer message."""

    masked_message: str
    order_id: int | None
    phone: PhoneNumber | None
    # The whole message is the value that Morgana had just asked for (order number or phone).
    answers_awaiting: bool


@dataclass(frozen=True)
class _PhoneSpan:
    start: int
    end: int
    phone: PhoneNumber


def _find_phones(text: str) -> list[_PhoneSpan]:
    spans = []
    for match in _PHONE_RE.finditer(text):
        local = re.sub(r"\D", "", match["local"] or match["bare"])
        digits = f"{match['area']}{local}" if match["area"] else local
        spans.append(_PhoneSpan(match.start(), match.end(), PhoneNumber(digits)))
    return spans


def _hide_long_digit_runs(text: str, replacement: str) -> str:
    def replace(match: re.Match[str]) -> str:
        digits = len(re.sub(r"\D", "", match[0]))
        return replacement if digits >= MIN_LONG_DIGIT_RUN else match[0]

    return _DIGIT_RUN_RE.sub(replace, text)


def mask_phones(text: str) -> str:
    """Replace each recognized phone with its masked form; text without a phone is unchanged.

    A second pass hides any other run of 9 or more digits (safety net for formats the phone
    expressions do not know), so the full phone never goes on in an unusual format.
    """
    masked = _replace_spans(text, _find_phones(text), lambda span: span.phone.masked)
    return _hide_long_digit_runs(masked, _HIDDEN_DIGITS)


def _replace_spans(
    text: str, spans: list[_PhoneSpan], replacement: Callable[[_PhoneSpan], str]
) -> str:
    pieces = []
    cursor = 0
    for span in spans:
        pieces.append(text[cursor : span.start])
        pieces.append(replacement(span))
        cursor = span.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def _order_id_by_cue(text: str) -> int | None:
    for match in _ORDER_RE.finditer(text):
        number = int(match["number"])
        if number >= 1:
            return number
    return None


def _isolated_order_id(message: str) -> int | None:
    match = _ISOLATED_NUMBER.fullmatch(message)
    if match is None:
        return None
    number = int(match["number"])
    return number if number >= 1 else None


def extract(message: str, awaiting: Awaiting | None) -> Extraction:
    """Mask every phone and extract the order number and the phone by rule (F04 spec §5).

    An order number or a phone alone in the message counts only when Morgana had asked for it
    (`awaiting`); a phone alone is masked in any case.
    """
    spans = _find_phones(message)
    masked = mask_phones(message)

    first_phone = spans[0].phone if spans else None
    without_phones = _replace_spans(message, spans, lambda _span: "")
    phone_alone = bool(spans) and _ONLY_PUNCTUATION.fullmatch(without_phones) is not None
    phone = first_phone if first_phone and (not phone_alone or awaiting is Awaiting.PHONE) else None

    if awaiting is Awaiting.ORDER_ID and (isolated := _isolated_order_id(message)) is not None:
        return Extraction(masked, isolated, phone, answers_awaiting=True)

    order_text = _hide_long_digit_runs(
        _replace_spans(message, spans, lambda _span: _PHONE_PLACEHOLDER), _PHONE_PLACEHOLDER
    )
    order_id = _order_id_by_cue(order_text)
    answers_phone = awaiting is Awaiting.PHONE and phone_alone
    return Extraction(masked, order_id, phone, answers_awaiting=answers_phone)
