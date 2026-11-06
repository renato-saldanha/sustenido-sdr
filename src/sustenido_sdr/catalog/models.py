"""Records of the catalog handler (F06 spec §5, §6): request, answer, items, outcomes and roles.

Every record is immutable. The answer keeps the facts grouped by item and, in `facts`, the whole
tuple (the answer's own facts first, then each item's, in item order) for the F05 fact block and
the F09 allowed values.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from sustenido_sdr.data.models import Availability
from sustenido_sdr.facts import Fact


class CatalogOutcome(StrEnum):
    """What kind of answer the catalog gave (decision order, F06 spec §6)."""

    PRODUCT = "product"
    AMBIGUOUS = "ambiguous"
    NOT_FOUND = "not_found"
    EMPTY_CATEGORY = "empty_category"
    LISTING = "listing"
    PROMOTIONS = "promotions"
    OPEN_QUESTION = "open_question"


class ItemRole(StrEnum):
    """Why a product is in the answer; `requested` and `suggested` get the detailed facts."""

    REQUESTED = "requested"
    ALTERNATIVE = "alternative"
    # The available product closest in price when no alternative is within ±30%.
    NEAREST = "nearest"
    CANDIDATE = "candidate"
    LISTED = "listed"
    PROMOTED = "promoted"
    SUGGESTED = "suggested"


def _entity(value: str | None) -> str | None:
    """Trimmed text; blank counts as absent."""
    if value is None:
        return None
    return value.strip() or None


@dataclass(frozen=True)
class CatalogRequest:
    """One `product` message, built by F05 from the F04 routing result.

    `message` is the masked message (Regra 10), never the original one; `product`, `category`
    and `max_price` are the router entities.
    """

    message: str
    product: str | None = None
    category: str | None = None
    max_price: Decimal | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "product", _entity(self.product))
        object.__setattr__(self, "category", _entity(self.category))
        price = self.max_price
        if price is None:
            return
        # Money never goes through float (Regra 4).
        if not isinstance(price, Decimal):
            raise TypeError("max_price must be a Decimal, never a float")
        if not price.is_finite() or price <= 0:
            raise ValueError("max_price must be a finite Decimal greater than 0")


@dataclass(frozen=True)
class CatalogItem:
    """A product in the answer: its role, its typed availability (F02) and its facts."""

    product_id: int
    role: ItemRole
    availability: Availability
    facts: tuple[Fact, ...]


@dataclass(frozen=True)
class CatalogAnswer:
    """The handler's answer: facts and flags for the F05 writer, never text to the customer.

    `total` and `remaining` (total minus the items shown) exist in `ambiguous`, `listing` and
    `promotions` and are `None` otherwise; `offer_handoff` asks F05 to offer the team.
    """

    outcome: CatalogOutcome
    items: tuple[CatalogItem, ...]
    facts: tuple[Fact, ...]
    total: int | None
    remaining: int | None
    offer_handoff: bool
