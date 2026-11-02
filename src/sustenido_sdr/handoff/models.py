"""Handoff types (PRD section 6 F10): the request, the file record and the outcome."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from sustenido_sdr.clock import APP_TZ
from sustenido_sdr.facts import Fact

# Regra 15: only the format is checked here; the session is issued by F11.
SESSION_ID_PATTERN = r"^[A-Za-z0-9_-]{6,64}$"
PROTOCOL_PATTERN = r"^ENC-[0-9]{8}-[0-9]{4}$"
PROTOCOL_PREFIX = "ENC-"
PROTOCOL_DATE_FORMAT = "%Y%m%d"
PROTOCOL_DATE_LENGTH = 8
PROTOCOL_SEQUENCE_LENGTH = 4
ORDER_ID_MIN = 1
ORDER_ID_MAX = 999999
SUMMARY_MIN_CHARS = 1
SUMMARY_MAX_CHARS = 300

SessionId = Annotated[str, StringConstraints(pattern=SESSION_ID_PATTERN)]
OrderId = Annotated[int, Field(strict=True, ge=ORDER_ID_MIN, le=ORDER_ID_MAX)]


class HandoffReason(StrEnum):
    COMPLAINT = "complaint"
    HUMAN_AGENT = "human_agent"
    WARRANTY = "warranty"
    SPECIAL_FREIGHT = "special_freight"
    DATA_DELETION = "data_deletion"
    RETURN_CONFIRMATION = "return_confirmation"
    OUT_OF_REACH = "out_of_reach"
    OTHER = "other"


class HandoffOutcomeStatus(StrEnum):
    REGISTERED = "registered"
    DUPLICATE = "duplicate"
    CONFIRMATION_REQUIRED = "confirmation_required"
    FAILED = "failed"


class HandoffRequest(BaseModel):
    """What the orchestration (F05) asks for. Immutable and validated on creation."""

    # The input may be personal data (summary, contact): validation errors never echo it.
    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    session_id: SessionId
    reason: HandoffReason
    # Free text from the customer and a personal contact: never shown by repr or str.
    summary: str = Field(repr=False)
    order_id: OrderId | None = None
    contact: str | None = Field(default=None, repr=False)
    confirmed: bool = Field(default=False, strict=True)


class HandoffRecord(BaseModel):
    """One line of `handoffs.jsonl`; the field order is the key order of the line."""

    model_config = ConfigDict(frozen=True, hide_input_in_errors=True)

    protocol: Annotated[str, StringConstraints(pattern=PROTOCOL_PATTERN)]
    created_at: datetime
    session_id: SessionId
    reason: HandoffReason
    summary: Annotated[
        str,
        StringConstraints(min_length=SUMMARY_MIN_CHARS, max_length=SUMMARY_MAX_CHARS),
    ]
    order_id: OrderId | None = None
    contact: str | None = None
    status: Literal["open"]

    @field_validator("created_at", mode="before")
    @classmethod
    def _created_at_is_an_instant_with_offset(cls, value: object) -> datetime:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, str):
            parsed = datetime.fromisoformat(value)
        else:
            raise ValueError("created_at must be a datetime or an ISO 8601 string")
        if parsed.utcoffset() is None:
            raise ValueError("created_at needs a UTC offset")
        return parsed

    @model_validator(mode="after")
    def _protocol_agrees_with_the_record(self) -> HandoffRecord:
        # A record whose protocol disagrees with its own date cannot be trusted.
        local_date = self.created_at.astimezone(APP_TZ).strftime(PROTOCOL_DATE_FORMAT)
        date_part = self.protocol[len(PROTOCOL_PREFIX) :][:PROTOCOL_DATE_LENGTH]
        if date_part != local_date:
            raise ValueError("protocol date differs from the local date of created_at")
        if int(self.protocol[-PROTOCOL_SEQUENCE_LENGTH:]) < 1:
            raise ValueError("protocol sequence starts at 0001")
        return self

    def to_json_dict(self) -> dict[str, object]:
        """The line as a plain dict, with `created_at` at second precision and its offset."""
        data = self.model_dump(mode="json")
        data["created_at"] = self.created_at.astimezone(APP_TZ).isoformat(timespec="seconds")
        return data


class HandoffOutcome(BaseModel):
    """What the service hands back to the caller. Immutable."""

    model_config = ConfigDict(frozen=True)

    status: HandoffOutcomeStatus
    protocol: str | None = None
    facts: tuple[Fact, ...] = ()
    return_notice: str | None = None
    offer_question: str | None = None
    ask_contact: bool = False
    contact_recorded: bool = False
    failure_message: str | None = None

    @property
    def registered(self) -> bool:
        """True only when the handoff is on disk (new or already there): Regra 16."""
        return self.status in (HandoffOutcomeStatus.REGISTERED, HandoffOutcomeStatus.DUPLICATE)
