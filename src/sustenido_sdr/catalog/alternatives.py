"""Alternatives for an unavailable product (zona vermelha; Regras 3 e 4; F06 spec §6).

A pure function: from a reference product and a pool of products it returns up to 3 alternatives
within ±30% of the reference table price or, when none is in range, the available product with
the closest price. It reads no data: the caller builds the pool with the exact query of F02. Only
`available` products are ever returned, whatever the pool holds (Regra 3), and prices are compared
as exact `Decimal`s, limits included (Regra 4).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sustenido_sdr.data.models import Availability, Product

ALTERNATIVES_MAX_ITEMS = 3
# Share of the reference table price, up and down, inside which a product is an alternative.
ALTERNATIVE_PRICE_RANGE = Decimal("0.30")
_ONE = Decimal("1")
_STRINGS_SPEC = "strings"


@dataclass(frozen=True)
class AlternativeSelection:
    """Up to 3 alternatives in range or, when there is none, the nearest available product."""

    alternatives: tuple[Product, ...]
    nearest: Product | None

    @property
    def offer_handoff(self) -> bool:
        """No equivalent in price: the team is offered, even with a nearest product."""
        return not self.alternatives


def select_alternatives(reference: Product, pool: Iterable[Product]) -> AlternativeSelection:
    """Pick the alternatives to `reference` from `pool`.

    In range, products with the same raw `strings` spec as the reference come first (no
    preference when the reference has none), then the smaller price difference, the lower price
    and the lower id; the first 3 are kept. Without any in range, the available product with the
    smallest price difference (then lower price, then lower id) is the nearest. The reference
    itself and any product that is not `available` are ignored.
    """
    candidates = [
        product
        for product in pool
        if product.availability is Availability.AVAILABLE
        and product.product_id != reference.product_id
    ]
    lowest = reference.price * (_ONE - ALTERNATIVE_PRICE_RANGE)
    highest = reference.price * (_ONE + ALTERNATIVE_PRICE_RANGE)
    wanted_strings = reference.specs.get(_STRINGS_SPEC)

    def closeness(product: Product) -> tuple[Decimal, Decimal, int]:
        return (abs(product.price - reference.price), product.price, product.product_id)

    def preference_then_closeness(product: Product) -> tuple[bool, Decimal, Decimal, int]:
        same_strings = (
            wanted_strings is not None and product.specs.get(_STRINGS_SPEC) == wanted_strings
        )
        return (not same_strings, *closeness(product))

    in_range = [product for product in candidates if lowest <= product.price <= highest]
    if in_range:
        ranked = sorted(in_range, key=preference_then_closeness)
        return AlternativeSelection(tuple(ranked[:ALTERNATIVES_MAX_ITEMS]), None)
    return AlternativeSelection((), min(candidates, key=closeness, default=None))
