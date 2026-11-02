"""Helpers of the catalog tests: fact lookup, the raw CSV oracle and index doubles.

Expected values come from the raw CSVs (through `tests/unit/data/helpers.py`) or from the PRD
numbers, never from the code under test.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal

from sustenido_sdr.facts import Fact, FactKind
from tests.unit.data.helpers import raw_row


def raw_product(product_id: int) -> dict[str, str]:
    """The product row of the versioned CSV, the independent oracle."""
    return raw_row("products", "product_id", product_id)


def raw_price(product_id: int) -> Decimal:
    """`price_brl` read as text, never through float (Regra 4)."""
    return Decimal(raw_product(product_id)["price_brl"])


def labels(facts: Iterable[Fact]) -> list[str]:
    return [fact.label for fact in facts]


def by_label(facts: Iterable[Fact]) -> dict[str, Fact]:
    """The facts of one item by label (a label appears once per item)."""
    found: dict[str, Fact] = {}
    for fact in facts:
        assert fact.label not in found, f"label repeated in one item: {fact.label}"
        found[fact.label] = fact
    return found


def canonical(facts: Iterable[Fact]) -> dict[str, str]:
    """Label -> canonical form (`R$ 2.199,00`, `12x`, `5%` or the text)."""
    return {label: fact.canonical for label, fact in by_label(facts).items()}


def percent_facts(facts: Iterable[Fact]) -> list[Fact]:
    return [fact for fact in facts if fact.kind is FactKind.PERCENT]


def carries_count(facts: Iterable[Fact], count: int) -> bool:
    """True if a fact has the stock count as value: the int itself or its text."""
    return any(
        (type(fact.value) is int and fact.value == count) or fact.value == str(count)
        for fact in facts
    )


class UnusedIndex:
    """Stands in for the product index on paths that must never use the semantic search."""

    def __len__(self) -> int:
        return 0

    def ranked_ids(self, query: str) -> tuple[int, ...]:
        raise AssertionError("this path must not call the semantic search")
