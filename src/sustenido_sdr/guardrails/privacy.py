"""Output privacy filter (F09 spec §6, Filtro de privacidade). Red zone (Regras 10, 11 and 14).

The filter finds, in a reply, the e-mail, the phone and the full name of any customer, a CPF and a
card number. The customer identifiers are handed in by the caller for one check and dropped when
it ends: the filter keeps no name, e-mail or phone, and a violation never carries what was found.
A first name alone, a surname alone, a city, a product name and the store contacts pass.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterable, Iterator

from sustenido_sdr.data.models import PersonalIdentifiers
from sustenido_sdr.data.search import normalize_name
from sustenido_sdr.guardrails.models import Violation, ViolationKind
from sustenido_sdr.guardrails.values import emails_in, phones_in

# The 9 final digits of the 50 customer phones are unique (F02 spec §3, Suposição 11).
PHONE_SUFFIX_DIGITS = 9
MIN_PHONE_RUN_DIGITS = 9
# Separators between two digits of a run: up to this many in a row, so " - " and ") " fit.
MAX_RUN_SEPARATORS = 3
CPF_DIGITS = 11
CARD_MIN_DIGITS = 13
CARD_MAX_DIGITS = 19
# A full name is two or more tokens of the same customer's name, in its order (PRD §6 F09).
MIN_NAME_TOKENS = 2
NAME_CONNECTORS = frozenset({"da", "de", "do", "das", "dos", "e"})

# A run of digits with spaces, dots, hyphens, dashes, parentheses, slashes or "+" between them:
# it catches a phone in an unusual format or glued to another number ("pedido 8 (67) 9...").
_DIGIT_RUN_RE = re.compile(rf"[0-9](?:[\s.\-‐-―−()/+]{{0,{MAX_RUN_SEPARATORS}}}[0-9])*")
_CPF_RE = re.compile(
    rf"(?<![0-9])(?:[0-9]{{3}}\.[0-9]{{3}}\.[0-9]{{3}}-[0-9]{{2}}|[0-9]{{{CPF_DIGITS}}})(?![0-9])"
)
_CARD_RE = re.compile(
    rf"(?<![0-9])[0-9](?:[ -]?[0-9]){{{CARD_MIN_DIGITS - 1},{CARD_MAX_DIGITS - 1}}}(?![0-9])"
)
# A name pair never crosses punctuation, quotes, a dash or a line break ("Obrigada, Ana! Clara").
_NAME_BREAK_RE = re.compile("[.,;:!?()\"'“”‘’«»‒-―\n]")


def _phone_candidates(text: str) -> Iterator[str]:
    yield from phones_in(text)
    for match in _DIGIT_RUN_RE.finditer(text):
        digits = re.sub(r"[^0-9]", "", match[0])
        if len(digits) >= MIN_PHONE_RUN_DIGITS:
            yield digits


def _has_customer_phone(text: str, phones: Iterable[str]) -> bool:
    suffixes = {phone[-PHONE_SUFFIX_DIGITS:] for phone in phones}
    return any(
        len(candidate) >= PHONE_SUFFIX_DIGITS and candidate[-PHONE_SUFFIX_DIGITS:] in suffixes
        for candidate in _phone_candidates(text)
    )


def _name_tokens(text: str) -> list[str]:
    return [token for token in normalize_name(text).split() if token not in NAME_CONNECTORS]


def _in_order(name: list[str], first: str, second: str) -> bool:
    return first in name and second in name[name.index(first) + 1 :]


def _has_customer_full_name(text: str, full_names: Iterable[str]) -> bool:
    names = [tokens for tokens in map(_name_tokens, full_names) if len(tokens) >= MIN_NAME_TOKENS]
    for segment in _NAME_BREAK_RE.split(text):
        for first, second in itertools.pairwise(_name_tokens(segment)):
            if any(_in_order(name, first, second) for name in names):
                return True
    return False


def find_personal_data(text: str, identifiers: PersonalIdentifiers) -> tuple[Violation, ...]:
    """The privacy violations of the text, at most one per kind, none with a value."""
    kinds = []
    if set(emails_in(text)) & identifiers.emails:
        kinds.append(ViolationKind.CUSTOMER_EMAIL)
    if _has_customer_phone(text, identifiers.phones):
        kinds.append(ViolationKind.CUSTOMER_PHONE)
    if _has_customer_full_name(text, identifiers.full_names):
        kinds.append(ViolationKind.CUSTOMER_FULL_NAME)
    if _CPF_RE.search(text):
        kinds.append(ViolationKind.CPF)
    if _CARD_RE.search(text):
        kinds.append(ViolationKind.CARD_NUMBER)
    return tuple(Violation(kind) for kind in kinds)
