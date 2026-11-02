"""Order lookup in two levels (F07 spec §5): one call per turn, made by F05 under the session's
turn lock.

Red zone (Regras 8 to 11). The order number alone gives level 1 (status and estimated delivery);
the owner's registered phone, or a session already verified as the owner, gives level 2. The
verification is written to disk before level 2 is released and keeps only the owner's
`customer_id`. The phone received exists only during the call: it is compared by F02 and never
stored, logged or returned (Regra 10).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING

from sustenido_sdr.orders.levels import level_1_facts, level_2_facts
from sustenido_sdr.orders.models import OrderLookupResult, OrderOutcome
from sustenido_sdr.session.models import SessionState

if TYPE_CHECKING:
    from sustenido_sdr.clock import Clock
    from sustenido_sdr.data.models import Order
    from sustenido_sdr.data.store import DataStore
    from sustenido_sdr.facts import Fact
    from sustenido_sdr.session.attempts import OrderAttemptStore
    from sustenido_sdr.session.store import SessionStore

# From the last confirmation of the phone (PRD §6 F07; Regra 9).
VERIFICATION_VALIDITY = timedelta(minutes=30)
# The order looked up in one turn, for a phone sent alone in the next (PRD §6 F07).
PENDING_ORDER_VALIDITY = timedelta(minutes=10)


def _within(start: datetime | None, validity: timedelta, now: datetime) -> bool:
    """Whether `now` is in `[start, start + validity)`, measured as elapsed time (UTC).

    A clock that went back (another REFERENCE_DATE) puts `now` before `start`, which is outside:
    a verification or a pending order from the "future" is not trusted (fail closed).
    """
    if start is None:
        return False
    elapsed = now.astimezone(UTC) - start.astimezone(UTC)
    return timedelta(0) <= elapsed < validity


def _changed(state: SessionState, **changes: object) -> SessionState:
    """A copy of the state with the changes, validated like a state read from disk."""
    return SessionState.model_validate(state.model_dump() | changes)


def _without_pending(state: SessionState) -> SessionState:
    return _changed(state, pending_order_id=None, pending_order_at=None)


def _without_expired(state: SessionState, now: datetime) -> tuple[SessionState, bool]:
    """The state without an expired verification or pending order, and whether the
    verification expired in this turn."""
    expired = False
    if state.verified_customer_id is not None and not _within(
        state.verified_at, VERIFICATION_VALIDITY, now
    ):
        state = _changed(state, verified_customer_id=None, verified_at=None)
        expired = True
    if state.pending_order_id is not None and not _within(
        state.pending_order_at, PENDING_ORDER_VALIDITY, now
    ):
        state = _without_pending(state)
    return state, expired


class OrderLookup:
    """The order lookup of one turn. Nothing is read or written at construction."""

    def __init__(
        self,
        data: DataStore,
        sessions: SessionStore,
        attempts: OrderAttemptStore,
        clock: Clock,
    ) -> None:
        self._data = data
        self._sessions = sessions
        self._attempts = attempts
        self._clock = clock

    def lookup(
        self, session_id: str, *, order_id: int | None = None, phone: str | None = None
    ) -> OrderLookupResult:
        """One turn: read the state once, decide, write what changed and return the result.

        `order_id` is the number F04 extracted, or `None`. `phone` is the text F05 takes from
        `PhoneNumber.reveal_digits()`, or `None`; it is only compared with the registered phone
        of the order's owner. Session errors (invalid or unknown ID) propagate: F05 validates the
        session at the start of the turn.
        """
        loaded = self._sessions.load_state(session_id)
        now = self._clock.now()
        state, expired = _without_expired(loaded, now)

        turn_order_id = order_id if order_id is not None else state.pending_order_id
        if turn_order_id is None:
            # No order in the turn: a phone is neither compared, counted nor kept, and nothing is
            # looked up by phone, name or e-mail (Regra 11).
            result = OrderLookupResult(OrderOutcome.ASK_ORDER_ID, verification_expired=expired)
            return self._finish(session_id, loaded, state, result)

        order = self._data.get_order(turn_order_id)
        if order is None:
            result = OrderLookupResult(
                OrderOutcome.NOT_FOUND, turn_order_id, verification_expired=expired
            )
            return self._finish(session_id, loaded, _without_pending(state), result)

        owner = self._data.order_owner(order.order_id)
        if owner is not None and state.verified_customer_id == owner.customer_id:
            # Already verified as the owner: the phone is ignored and `verified_at` stays, so
            # looking up again does not extend the verification.
            result = self._result(OrderOutcome.LEVEL_2, order, level_2_facts(order, owner), expired)
            return self._finish(session_id, loaded, _without_pending(state), result)

        # Any existing order looked up without level 2 becomes the pending order.
        pending = _changed(state, pending_order_id=order.order_id, pending_order_at=now)
        level_1 = level_1_facts(order)
        if phone is None:
            result = self._result(OrderOutcome.LEVEL_1, order, level_1, expired)
            return self._finish(session_id, loaded, pending, result)

        if owner is not None and self._data.phone_matches(owner.customer_id, phone):
            verified = _changed(
                state,
                verified_customer_id=owner.customer_id,
                verified_at=now,
                pending_order_id=None,
                pending_order_at=None,
            )
            # Written before level 2 is released: never verified only in memory (Regra 9).
            self._sessions.save_state(session_id, verified)
            return self._result(OrderOutcome.LEVEL_2, order, level_2_facts(order, owner), expired)

        result = self._result(OrderOutcome.WRONG_PHONE, order, level_1, expired)
        return self._finish(session_id, loaded, pending, result)

    def _finish(
        self,
        session_id: str,
        loaded: SessionState,
        state: SessionState,
        result: OrderLookupResult,
    ) -> OrderLookupResult:
        """Write the state once, at the end of the turn, only if it changed."""
        if state != loaded:
            self._sessions.save_state(session_id, state)
        return result

    @staticmethod
    def _result(
        outcome: OrderOutcome, order: Order, facts: tuple[Fact, ...], expired: bool
    ) -> OrderLookupResult:
        return OrderLookupResult(outcome, order.order_id, facts, verification_expired=expired)
