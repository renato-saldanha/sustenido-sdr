"""Order lookup in two levels (PRD §6 F07): the handler of the `order` intent, consumed by F05.

Red zone (Regras 8 to 11). Nothing is read or written at import time.
"""

from sustenido_sdr.orders.models import BlockScope, OrderLookupResult, OrderOutcome
from sustenido_sdr.orders.service import (
    MAX_WRONG_PHONE_ATTEMPTS,
    ORDER_BLOCK_DURATION,
    PENDING_ORDER_VALIDITY,
    VERIFICATION_VALIDITY,
    OrderLookup,
)

__all__ = [
    "MAX_WRONG_PHONE_ATTEMPTS",
    "ORDER_BLOCK_DURATION",
    "PENDING_ORDER_VALIDITY",
    "VERIFICATION_VALIDITY",
    "BlockScope",
    "OrderLookup",
    "OrderLookupResult",
    "OrderOutcome",
]
