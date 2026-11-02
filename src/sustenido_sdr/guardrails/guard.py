"""The guardrails facade and the guard step (F09 spec §5). Red zone (Regras 1, 2, 11 and 14).

`Guardrails` gets the F02 store by its constructor and reads only the catalog vocabulary there
(for the product name stretches that look like a value). The customer identifiers are read on
each privacy check and dropped when it ends; the facade never keeps them.

`guard` checks a draft and asks for one regeneration at most. A draft that was rejected, or that
could not be checked, never goes out: the safe text goes instead (Regra 2). The logs carry the
class of each violation, never a value, a customer datum or the text of the reply (Regra 14).
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

from sustenido_sdr.facts import Fact
from sustenido_sdr.guardrails import texts
from sustenido_sdr.guardrails.models import (
    GuardOutcome,
    GuardStatus,
    Regenerate,
    ScopeResponse,
    ValidationResult,
    Violation,
)
from sustenido_sdr.guardrails.privacy import find_personal_data
from sustenido_sdr.guardrails.scope import build_scope_response
from sustenido_sdr.guardrails.validator import build_allowed_values, check_reply
from sustenido_sdr.guardrails.values import ValueExtractor
from sustenido_sdr.router.models import RoutingResult

if TYPE_CHECKING:
    # Only for the annotation: importing the store at run time would load pandas.
    from sustenido_sdr.data.store import DataStore

logger = logging.getLogger(__name__)

# One regeneration after a rejected draft (PRD §6 F05 and F09; limites-criticos.md).
MAX_REGENERATIONS = 1


def safe_text(facts: Sequence[Fact]) -> str:
    """The facts as `<label>: <canonical form>`, or the offer to ask the team when there are none.

    It is valid by construction: the label and the canonical form of each fact are in the list of
    allowed values.
    """
    if not facts:
        return texts.NO_FACTS_SAFE_TEXT
    return f"{texts.SAFE_TEXT_PREFIX}{texts.render_facts(facts)}."


def _log_violations(violations: Iterable[Violation]) -> None:
    for violation in violations:
        value_kind = violation.value_kind.value if violation.value_kind is not None else "-"
        logger.warning(
            "guardrail violation: kind=%s value_kind=%s", violation.kind.value, value_kind
        )


class Guardrails:
    """Scope replies, the value validator, the privacy filter and the guard step (F09)."""

    def __init__(self, store: DataStore) -> None:
        self._store = store
        self._extractor = ValueExtractor(store.catalog_vocabulary().product_names)

    def scope_response(
        self, routing: RoutingResult, *, facts: Sequence[Fact] = ()
    ) -> ScopeResponse | None:
        """The scope reply of the routing, or `None` when no case applies.

        `facts` are used only in a discount refusal. A store error propagates to the caller.
        """
        return build_scope_response(
            routing, resolve_category=self._store.resolve_category, facts=facts
        )

    def validate(
        self,
        reply: str,
        *,
        facts: Sequence[Fact] = (),
        customer_message: str = "",
        extra_values: Iterable[str] = (),
    ) -> ValidationResult:
        """The value, campaign and privacy violations of the reply (empty: approved)."""
        allowed = build_allowed_values(
            self._extractor,
            facts=tuple(facts),
            customer_message=customer_message,
            extra_values=tuple(extra_values),
        )
        violations = check_reply(reply, extractor=self._extractor, allowed=allowed)
        # No repeats across the two groups: the privacy kinds are never value kinds.
        return ValidationResult((*violations, *self.find_personal_data(reply)))

    def find_personal_data(self, text: str) -> tuple[Violation, ...]:
        """Only the privacy filter: no violation carries a value."""
        return find_personal_data(text, self._store.personal_identifiers())

    def guard(
        self,
        draft: str,
        *,
        regenerate: Regenerate,
        facts: Sequence[Fact] = (),
        customer_message: str = "",
        extra_values: Iterable[str] = (),
    ) -> GuardOutcome:
        """Approve the draft, regenerate it once, or replace it by the safe text (Regra 2).

        `regenerate` receives the violations and returns a new draft; an error it raises goes to
        the caller, which owns the model failure policy (F05), and no text is returned.
        """
        known_facts = tuple(facts)
        extras = tuple(extra_values)
        text = draft
        violations: tuple[Violation, ...] = ()
        for attempt in range(MAX_REGENERATIONS + 1):
            regenerated = attempt > 0
            checked = self._checked(text, known_facts, customer_message, extras)
            if checked is None:
                # Nothing was verified, so no draft goes out, not even a regenerated one.
                return GuardOutcome(
                    safe_text(known_facts), GuardStatus.FAIL_CLOSED, regenerated, violations
                )
            if not checked:
                status = (
                    GuardStatus.APPROVED_AFTER_REGENERATION if regenerated else GuardStatus.APPROVED
                )
                return GuardOutcome(text, status, regenerated, violations)
            violations = checked
            _log_violations(violations)
            if attempt < MAX_REGENERATIONS:
                text = regenerate(violations)
        # Rejected again after the last regeneration: personal data that persists gets the
        # privacy text; anything else gets the facts, or the offer to ask the team.
        privacy = any(violation.is_privacy for violation in violations)
        status = GuardStatus.PRIVACY_TEXT if privacy else GuardStatus.SAFE_TEXT
        logger.warning("guardrail replaced the reply: status=%s", status.value)
        replacement = texts.PRIVACY_SAFE_TEXT if privacy else safe_text(known_facts)
        return GuardOutcome(replacement, status, True, violations)

    def _checked(
        self,
        text: str,
        facts: Sequence[Fact],
        customer_message: str,
        extra_values: Sequence[str],
    ) -> tuple[Violation, ...] | None:
        """The violations of the text, or `None` when the check itself failed.

        A failure is logged with the type of the error and its frames only: the message of the
        error may hold text of the reply or customer data (Regra 14).
        """
        try:
            result = self.validate(
                text, facts=facts, customer_message=customer_message, extra_values=extra_values
            )
        except Exception as error:  # noqa: BLE001 - fail closed: any failure of the check
            frames = "".join(traceback.format_tb(error.__traceback__))
            logger.error("guardrail check failed: %s\n%s", type(error).__name__, frames)
            return None
        return result.violations
