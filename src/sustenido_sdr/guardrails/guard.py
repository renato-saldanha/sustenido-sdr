"""The guardrails facade (F09 spec §5). Red zone (Regras 1, 2, 11 and 14).

`Guardrails` gets the F02 store by its constructor and reads only the catalog vocabulary there
(for the product name stretches that look like a value). The customer identifiers are read on
each privacy check and dropped when it ends; the facade never keeps them.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import TYPE_CHECKING

from sustenido_sdr.facts import Fact
from sustenido_sdr.guardrails.models import ScopeResponse, ValidationResult, Violation
from sustenido_sdr.guardrails.privacy import find_personal_data
from sustenido_sdr.guardrails.scope import build_scope_response
from sustenido_sdr.guardrails.validator import build_allowed_values, check_reply
from sustenido_sdr.guardrails.values import ValueExtractor
from sustenido_sdr.router.models import RoutingResult

if TYPE_CHECKING:
    # Only for the annotation: importing the store at run time would load pandas.
    from sustenido_sdr.data.store import DataStore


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
