"""Intent router (PRD §6 F04): classifies each message and extracts the order number and phone."""

from sustenido_sdr.router.models import (
    AccessoryType,
    Awaiting,
    Entities,
    HistoryMessage,
    Intent,
    PhoneNumber,
    PolicyTopic,
    Role,
    RoutingResult,
)
from sustenido_sdr.router.service import IntentRouter, RouterUnavailableError, build_router

__all__ = [
    "AccessoryType",
    "Awaiting",
    "Entities",
    "HistoryMessage",
    "Intent",
    "IntentRouter",
    "PhoneNumber",
    "PolicyTopic",
    "Role",
    "RouterUnavailableError",
    "RoutingResult",
    "build_router",
]
