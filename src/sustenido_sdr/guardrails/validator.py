"""Allowed values and the check of a reply (F09 spec §6). Red zone (Regras 1, 2 and 6).

The allowed list is built with the same extractor and canonical form as the reply, from: the
canonical form and the label of each fact (the whole text of `policy` facts included); the
caller's extra values; the fixed-text constants; and, from the masked customer message, only money
and order numbers, with no money when the message asks for a discount. Each value read in the
reply needs the same class and canonical form in the list. A percentage in a sentence that names a
campaign of the manual is rejected even when the list has it.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Sequence

from sustenido_sdr.data.search import normalize_name
from sustenido_sdr.facts import Fact, allowed_values
from sustenido_sdr.guardrails.models import VALUELESS_KINDS, ValueKind, Violation, ViolationKind
from sustenido_sdr.guardrails.scope import is_discount_request
from sustenido_sdr.guardrails.texts import CAMPAIGN_NAMES, FIXED_TEXT_CONSTANTS
from sustenido_sdr.guardrails.values import FoundValue, ValueExtractor

# The classes taken from the customer's own message (F09 spec, Suposição 6): echoing a percentage,
# a deadline, an installment or a date the customer wrote would promise what no fact says.
CUSTOMER_VALUE_KINDS = frozenset({ValueKind.MONEY, ValueKind.ORDER_NUMBER})
# A phone with the area code has 10 (landline) or 11 (mobile) digits.
PHONE_WITH_AREA_CODE_DIGITS = 10

# A sentence ends in ".", "!" or "?" followed by a space or the end, or at a line break.
_SENTENCE_END = re.compile(r"[.!?]+(?=\s|$)|\n")
_CAMPAIGNS = tuple(normalize_name(name) for name in CAMPAIGN_NAMES)


class AllowedValues:
    """The canonical forms allowed for each value class."""

    def __init__(self, values: Iterable[FoundValue]) -> None:
        self._by_kind: dict[ValueKind, set[str]] = defaultdict(set)
        for value in values:
            self._by_kind[value.kind].add(value.canonical)

    def allows(self, value: FoundValue) -> bool:
        allowed = self._by_kind.get(value.kind, set())
        if value.kind is ValueKind.PHONE and len(value.canonical) < PHONE_WITH_AREA_CODE_DIGITS:
            # Without the area code, the digits must end an allowed phone (Suposição 11).
            return any(phone.endswith(value.canonical) for phone in allowed)
        return value.canonical in allowed


def build_allowed_values(
    extractor: ValueExtractor,
    *,
    facts: Sequence[Fact],
    customer_message: str,
    extra_values: Iterable[str],
) -> AllowedValues:
    sources = [
        *allowed_values(facts, extra_values),
        *(fact.label for fact in facts),
        *FIXED_TEXT_CONSTANTS,
    ]
    found = [value for source in sources for value in extractor.extract(source)]
    customer_kinds = CUSTOMER_VALUE_KINDS
    if is_discount_request(customer_message):
        # "faz por R$ 9.000?" answered with "fechado" would be a discount granted (Regra 6).
        customer_kinds = customer_kinds - {ValueKind.MONEY}
    found += [
        value for value in extractor.extract(customer_message) if value.kind in customer_kinds
    ]
    return AllowedValues(found)


def _sentences(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    for match in _SENTENCE_END.finditer(text):
        yield start, match.end()
        start = match.end()
    if start < len(text):
        yield start, len(text)


def _names_a_campaign(sentence: str) -> bool:
    words = f" {normalize_name(sentence)} "
    return any(f" {campaign} " in words for campaign in _CAMPAIGNS)


def check_reply(
    reply: str, *, extractor: ValueExtractor, allowed: AllowedValues
) -> tuple[Violation, ...]:
    """The value and campaign violations of the reply, in reply order, without repeats."""
    campaign_sentences = [
        (start, end) for start, end in _sentences(reply) if _names_a_campaign(reply[start:end])
    ]
    violations = []
    for value in extractor.extract(reply):
        in_campaign = any(start <= value.start < end for start, end in campaign_sentences)
        if value.kind is ValueKind.PERCENT and in_campaign:
            violations.append(
                Violation(ViolationKind.CAMPAIGN_PERCENT, value.kind, value.canonical)
            )
        elif not allowed.allows(value):
            shown = None if value.kind in VALUELESS_KINDS else value.canonical
            violations.append(Violation(ViolationKind.VALUE_NOT_ALLOWED, value.kind, shown))
    return tuple(dict.fromkeys(violations))
