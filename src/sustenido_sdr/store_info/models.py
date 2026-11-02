"""Types of the store information (F08 spec §6): closed lists and immutable results.

Money is `Decimal` (Regra 4) and instants carry the timezone of the application clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
from decimal import Decimal
from enum import StrEnum

from sustenido_sdr.facts import Fact


class StoreInfoTopic(StrEnum):
    """The policy topics of the F08: the same values as the router's policy topic (F04), which
    the F05 converts by value, so this package never imports the router."""

    HOURS = "hours"
    CONTACT = "contact"
    PAYMENT = "payment"
    RETURNS = "returns"
    SHIPPING = "shipping"
    WARRANTY = "warranty"
    CAMPAIGNS = "campaigns"
    PRIVACY = "privacy"
    OTHER = "other"


class ShippingRegion(StrEnum):
    METRO = "metro"  # metropolitan region of Campo Grande
    OTHER_CITY = "other_city"
    UNKNOWN = "unknown"


class UnknownSubject(StrEnum):
    """Subjects the manual does not cover (PRD §6 F08): "no information" and the hand-off offer."""

    STORE_PICKUP = "store_pickup"
    SUNDAY_DELIVERY = "sunday_delivery"
    VOLTAGE = "voltage"


@dataclass(frozen=True)
class StoreStatus:
    """Whether the store is open at the clock instant and, if closed, when it opens again."""

    is_open: bool
    checked_at: datetime
    closes_at: time | None
    next_opening: datetime | None
    next_opening_text: str | None
    holiday_caveat: bool
    facts: tuple[Fact, ...]


@dataclass(frozen=True)
class ShippingInfo:
    """The destination region and, only in the metropolitan region with an order value, the fee."""

    region: ShippingRegion
    order_total: Decimal | None
    fee: Decimal | None
    free_shipping: bool | None


@dataclass(frozen=True)
class StoreInfoAnswer:
    """The policy facts for one question and the flags the F05 writes the answer from."""

    topic: StoreInfoTopic
    facts: tuple[Fact, ...]
    sections: tuple[str, ...]
    no_information: bool
    offer_handoff: bool
    unknown_subject: UnknownSubject | None
    store_status: StoreStatus | None
    shipping: ShippingInfo | None
    see_active_promotions: bool
