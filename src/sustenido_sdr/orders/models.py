"""Result of one order lookup turn (F07 spec §6): the outcome, the facts and typed indicators.

The result never carries the phone received, the `customer_id`, or any field that tells who owns
the order or whose phone it is (Regras 8, 10 and 11). The text shown to the customer is F05's.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sustenido_sdr.facts import Fact


class OrderOutcome(StrEnum):
    ASK_ORDER_ID = "ask_order_id"
    NOT_FOUND = "not_found"
    LEVEL_1 = "level_1"
    LEVEL_2 = "level_2"
    WRONG_PHONE = "wrong_phone"
    BLOCKED = "blocked"
    DETAILS_UNAVAILABLE = "details_unavailable"


class BlockScope(StrEnum):
    # For the rest of the session.
    SESSION = "session"
    # For 30 minutes after the last wrong phone, in any session.
    ORDER = "order"


@dataclass(frozen=True)
class OrderLookupResult:
    """Immutable. `facts` follow the F01 fact contract; the rest are indicators for F05.

    `order_id` and `attempts_left` have no `FactKind`, so F05 hands them to F09 as extra allowed
    values when they are present.
    """

    outcome: OrderOutcome
    order_id: int | None = None
    facts: tuple[Fact, ...] = ()
    # Only in `wrong_phone` (1 or 2).
    attempts_left: int | None = None
    # Only in `blocked`.
    block: BlockScope | None = None
    # True in the turn in which an expired verification was found and removed.
    verification_expired: bool = False
