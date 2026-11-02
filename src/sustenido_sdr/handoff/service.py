"""The handoff service (PRD section 6 F10): confirmation, deduplication, protocol and facts.

Zona vermelha (Regra 16): the protocol only exists after the line is on disk, and the summary and
contact are sanitized here, in code, before anything is written. The service keeps no state
between turns: the caller (F05) says whether the customer already accepted.

Logs carry the protocol, reason, session, order, status and error type, never the summary or the
contact (Regras 10 and 14).
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from sustenido_sdr.clock import APP_TZ, Clock
from sustenido_sdr.config import Settings
from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.handoff.models import (
    PROTOCOL_DATE_FORMAT,
    PROTOCOL_PREFIX,
    PROTOCOL_SEQUENCE_LENGTH,
    HandoffOutcome,
    HandoffOutcomeStatus,
    HandoffReason,
    HandoffRecord,
    HandoffRequest,
)
from sustenido_sdr.handoff.sanitize import normalize_contact, sanitize_summary
from sustenido_sdr.handoff.store import (
    LOCK_TIMEOUT_SECONDS,
    HandoffStore,
    HandoffStoreError,
    HandoffTransaction,
    ReplaceFile,
)

logger = logging.getLogger(__name__)

RETURN_DEADLINE = "24 horas úteis"
RETURN_NOTICE = "retorno em até 24 horas úteis"
OFFER_QUESTION = "Quer que eu encaminhe para a equipe?"
CONTACT_QUESTION = "Quer deixar um telefone ou e-mail pra gente te chamar?"
FAILURE_MESSAGE = (
    "Não consegui registrar agora. Chama a equipe no WhatsApp (67) 3321-4500 que eles resolvem."
)
STORE_WHATSAPP = "(67) 3321-4500"
DEDUP_WINDOW = timedelta(minutes=10)
MAX_DAILY_SEQUENCE = 9999

PROTOCOL_FACT_LABEL = "protocolo do encaminhamento"
PROTOCOL_FACT_SOURCE = "handoffs.jsonl"
DEADLINE_FACT_LABEL = "prazo de retorno da equipe"
DEADLINE_FACT_SOURCE = "manual §7.3"
WHATSAPP_FACT_LABEL = "WhatsApp da loja"
WHATSAPP_FACT_SOURCE = "manual §7"


class _SequenceExhaustedError(Exception):
    """The day already has `MAX_DAILY_SEQUENCE` protocols."""


class HandoffService:
    """Registers handoffs to the human team in `handoffs.jsonl` (the pilot's simulated queue)."""

    def __init__(
        self,
        history_dir: Path,
        clock: Clock,
        *,
        lock_timeout_seconds: float = LOCK_TIMEOUT_SECONDS,
        replace_file: ReplaceFile = os.replace,
    ) -> None:
        self._clock = clock
        self._store = HandoffStore(
            history_dir,
            clock,
            lock_timeout_seconds=lock_timeout_seconds,
            replace_file=replace_file,
        )

    def request(self, request: HandoffRequest) -> HandoffOutcome:
        """Register the handoff, reuse the one already there, or say what is missing.

        Synchronous: callers in `async` code use `asyncio.to_thread`. It never raises for I/O or
        lock problems: those become a `failed` outcome with the store's WhatsApp.
        """
        if request.reason is not HandoffReason.COMPLAINT and not request.confirmed:
            return HandoffOutcome(
                status=HandoffOutcomeStatus.CONFIRMATION_REQUIRED,
                offer_question=OFFER_QUESTION,
            )
        summary = sanitize_summary(request.summary)
        contact = self._valid_contact(request)
        now = self._clock.now().astimezone(APP_TZ).replace(microsecond=0)
        try:
            with self._store.transaction() as transaction:
                return self._register(transaction, request, summary, contact, now)
        except HandoffStoreError as error:
            return self._failed(request, error)
        except _SequenceExhaustedError as error:
            return self._failed(request, error)

    def _valid_contact(self, request: HandoffRequest) -> str | None:
        if request.contact is None:
            return None
        contact = normalize_contact(request.contact)
        if contact is None:
            # The value is never logged: it may be a CPF or a card number.
            logger.warning(
                "handoff contact discarded (not a phone or e-mail): session=%s", request.session_id
            )
        return contact

    def _register(
        self,
        transaction: HandoffTransaction,
        request: HandoffRequest,
        summary: str,
        contact: str | None,
        now: datetime,
    ) -> HandoffOutcome:
        existing = _find_duplicate(transaction.records, request, now)
        if existing is not None:
            return self._reuse(transaction, existing, request, contact)
        record = HandoffRecord(
            protocol=_next_protocol(transaction.known_protocols, now),
            created_at=now,
            session_id=request.session_id,
            reason=request.reason,
            summary=summary,
            order_id=request.order_id,
            contact=contact,
            status="open",
        )
        transaction.commit([*transaction.records, record])
        logger.info(
            "handoff registered: protocol=%s reason=%s session=%s order=%s",
            record.protocol,
            record.reason.value,
            record.session_id,
            record.order_id,
        )
        return _registered(HandoffOutcomeStatus.REGISTERED, record)

    def _reuse(
        self,
        transaction: HandoffTransaction,
        existing: HandoffRecord,
        request: HandoffRequest,
        contact: str | None,
    ) -> HandoffOutcome:
        kept = existing
        if existing.contact is None and contact is not None:
            updated = existing.model_copy(update={"contact": contact})
            records = [updated if record is existing else record for record in transaction.records]
            try:
                transaction.commit(records)
            except HandoffStoreError as error:
                # The existing record stays as it was; the handoff itself is still registered.
                _log_failure("handoff contact not attached", request, error)
            else:
                kept = updated
        logger.info(
            "handoff duplicate: protocol=%s reason=%s session=%s order=%s",
            kept.protocol,
            kept.reason.value,
            kept.session_id,
            kept.order_id,
        )
        return _registered(HandoffOutcomeStatus.DUPLICATE, kept)

    def _failed(self, request: HandoffRequest, error: Exception) -> HandoffOutcome:
        _log_failure("handoff not registered", request, error)
        return HandoffOutcome(
            status=HandoffOutcomeStatus.FAILED,
            facts=(
                Fact(
                    kind=FactKind.CONTACT,
                    value=STORE_WHATSAPP,
                    label=WHATSAPP_FACT_LABEL,
                    source=WHATSAPP_FACT_SOURCE,
                ),
            ),
            failure_message=FAILURE_MESSAGE,
        )


def build_handoff_service(settings: Settings, clock: Clock) -> HandoffService:
    """The service for the configured history directory. Nothing is read or written here."""
    return HandoffService(settings.history_dir, clock)


def _log_failure(message: str, request: HandoffRequest, error: Exception) -> None:
    cause = error.__cause__ if error.__cause__ is not None else error
    logger.error(
        "%s: reason=%s session=%s order=%s error=%s cause=%s",
        message,
        request.reason.value,
        request.session_id,
        request.order_id,
        type(error).__name__,
        type(cause).__name__,
        exc_info=error,
    )


def _find_duplicate(
    records: tuple[HandoffRecord, ...], request: HandoffRequest, now: datetime
) -> HandoffRecord | None:
    """The newest open record of the same session, reason and order inside the window.

    The window is inclusive: 0 <= now - created_at <= 10 minutes. A missing order matches a
    missing order.
    """
    matches = [
        record
        for record in records
        if record.status == "open"
        and record.session_id == request.session_id
        and record.reason is request.reason
        and record.order_id == request.order_id
        and timedelta(0) <= now - record.created_at <= DEDUP_WINDOW
    ]
    return max(matches, key=lambda record: record.created_at, default=None)


def _next_protocol(known_protocols: tuple[str, ...], now: datetime) -> str:
    """`ENC-AAAAMMDD-NNNN`: the highest sequence of the day among the known protocols, plus one."""
    day = now.strftime(PROTOCOL_DATE_FORMAT)
    prefix = f"{PROTOCOL_PREFIX}{day}-"
    used = [
        int(protocol[len(prefix) :]) for protocol in known_protocols if protocol.startswith(prefix)
    ]
    sequence = max(used, default=0) + 1
    if sequence > MAX_DAILY_SEQUENCE:
        raise _SequenceExhaustedError(f"daily handoff sequence is over {MAX_DAILY_SEQUENCE}")
    return f"{prefix}{sequence:0{PROTOCOL_SEQUENCE_LENGTH}d}"


def _registered(status: HandoffOutcomeStatus, record: HandoffRecord) -> HandoffOutcome:
    return HandoffOutcome(
        status=status,
        protocol=record.protocol,
        facts=(
            Fact(
                kind=FactKind.PROTOCOL,
                value=record.protocol,
                label=PROTOCOL_FACT_LABEL,
                source=PROTOCOL_FACT_SOURCE,
            ),
            Fact(
                kind=FactKind.DEADLINE,
                value=RETURN_DEADLINE,
                label=DEADLINE_FACT_LABEL,
                source=DEADLINE_FACT_SOURCE,
            ),
        ),
        return_notice=RETURN_NOTICE,
        ask_contact=record.contact is None,
        contact_recorded=record.contact is not None,
    )
