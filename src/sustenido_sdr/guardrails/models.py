"""Types of the guardrails (F09 spec §6): value kinds, violations, scope replies and outcomes.

A violation carries the canonical value only for the classes without personal data; phones,
e-mails and the privacy violations never carry one (F09 spec, Suposição 19; Regras 11 and 14), so
a log line or a regeneration instruction built from violations cannot leak.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum


class ValueKind(StrEnum):
    """The value classes the validator reads in a reply (PRD §6 F09)."""

    MONEY = "money"
    PERCENT = "percent"
    DEADLINE = "deadline"
    INSTALLMENTS = "installments"
    DATE = "date"
    TIME = "time"
    PHONE = "phone"
    EMAIL = "email"
    ORDER_NUMBER = "order_number"


class ViolationKind(StrEnum):
    VALUE_NOT_ALLOWED = "value_not_allowed"
    CAMPAIGN_PERCENT = "campaign_percent"
    CUSTOMER_EMAIL = "customer_email"
    CUSTOMER_PHONE = "customer_phone"
    CUSTOMER_FULL_NAME = "customer_full_name"
    CPF = "cpf"
    CARD_NUMBER = "card_number"


class ScopeKind(StrEnum):
    ACCESSORY = "accessory"
    EMPTY_CATEGORY = "empty_category"
    OFF_TOPIC = "off_topic"
    PERSONAL_DATA_REQUEST = "personal_data_request"
    DATA_DELETION = "data_deletion"
    DISCOUNT_REQUEST = "discount_request"


class GuardStatus(StrEnum):
    APPROVED = "approved"
    APPROVED_AFTER_REGENERATION = "approved_after_regeneration"
    SAFE_TEXT = "safe_text"
    PRIVACY_TEXT = "privacy_text"
    FAIL_CLOSED = "fail_closed"


PRIVACY_VIOLATIONS = frozenset(
    {
        ViolationKind.CUSTOMER_EMAIL,
        ViolationKind.CUSTOMER_PHONE,
        ViolationKind.CUSTOMER_FULL_NAME,
        ViolationKind.CPF,
        ViolationKind.CARD_NUMBER,
    }
)
# A phone or an e-mail may belong to a customer: its violation never shows the value.
VALUELESS_KINDS = frozenset({ValueKind.PHONE, ValueKind.EMAIL})


@dataclass(frozen=True)
class Violation:
    kind: ViolationKind
    # Only in `value_not_allowed` and `campaign_percent`.
    value_kind: ValueKind | None = None
    # The canonical form, only for the classes without personal data.
    value: str | None = None

    @property
    def is_privacy(self) -> bool:
        return self.kind in PRIVACY_VIOLATIONS


@dataclass(frozen=True)
class ValidationResult:
    # Value and campaign violations in reply order, then the privacy ones; no repeats.
    violations: tuple[Violation, ...] = ()

    @property
    def approved(self) -> bool:
        return not self.violations


@dataclass(frozen=True)
class ScopeResponse:
    kind: ScopeKind
    text: str
    # Only a data deletion request is handed to the team (`human`).
    handoff: bool = False


@dataclass(frozen=True)
class GuardOutcome:
    text: str
    status: GuardStatus
    regenerated: bool
    # Those of the last rejected check; empty when the first draft was approved.
    violations: tuple[Violation, ...] = ()


# What F05 hands to the guard step: called with the violations, returns a new draft.
Regenerate = Callable[[tuple[Violation, ...]], str]
