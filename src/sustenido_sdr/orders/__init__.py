"""Order lookup in two levels (PRD §6 F07): the handler of the `order` intent, consumed by F05.

Red zone (Regras 8 to 11). Nothing is read or written at import time.
"""

from sustenido_sdr.orders.models import BlockScope, OrderLookupResult, OrderOutcome
from sustenido_sdr.orders.service import OrderLookup

__all__ = [
    "BlockScope",
    "OrderLookup",
    "OrderLookupResult",
    "OrderOutcome",
]
