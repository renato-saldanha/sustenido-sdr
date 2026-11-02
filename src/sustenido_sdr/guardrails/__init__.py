"""Guardrails (PRD §6 F09): scope replies, the value validator and the output privacy filter.

F05 uses `Guardrails` (scope replies, the validation and the guard step with one regeneration), the
safe text, the types of the results and the fixed texts it shares with this package.
"""

from sustenido_sdr.guardrails.guard import Guardrails, safe_text
from sustenido_sdr.guardrails.models import (
    GuardOutcome,
    GuardStatus,
    Regenerate,
    ScopeKind,
    ScopeResponse,
    ValidationResult,
    ValueKind,
    Violation,
    ViolationKind,
)
from sustenido_sdr.guardrails.texts import (
    HANDOFF_MESSAGE,
    NO_FACTS_SAFE_TEXT,
    PRIVACY_SAFE_TEXT,
    UNKNOWN_PRODUCT_TEXT,
)

__all__ = [
    "HANDOFF_MESSAGE",
    "NO_FACTS_SAFE_TEXT",
    "PRIVACY_SAFE_TEXT",
    "UNKNOWN_PRODUCT_TEXT",
    "GuardOutcome",
    "GuardStatus",
    "Guardrails",
    "Regenerate",
    "ScopeKind",
    "ScopeResponse",
    "ValidationResult",
    "ValueKind",
    "Violation",
    "ViolationKind",
    "safe_text",
]
