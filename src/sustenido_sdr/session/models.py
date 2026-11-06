"""Persisted models of the session layer: the three file formats of F11 spec §6.

All of them are immutable and refuse unknown fields, a version other than 1 and a date-time
without a time zone: a file that breaks any of these is treated as unreadable by the store.
Validation errors never carry the input (`hide_input_in_errors`), since it may be personal data
(Regras 10, 14). The session state has no phone field, by design (Regra 10).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    field_validator,
    model_serializer,
    model_validator,
)

from sustenido_sdr.clock import APP_TZ

FILE_FORMAT_VERSION = 1
RECENT_PRODUCTS_MAX = 3

# The application clock is in America/Campo_Grande; files carry the offset, and the value read
# back is brought to the same zone.
AppDatetime = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(APP_TZ))]
PositiveId = Annotated[int, Field(strict=True, ge=1)]
NonEmptyText = Annotated[str, StringConstraints(min_length=1)]


class MessageRole(StrEnum):
    CUSTOMER = "customer"
    ASSISTANT = "assistant"


class _PersistedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)


class StoredMessage(_PersistedModel):
    """One message of the conversation; the customer's text is already phone-masked."""

    role: MessageRole
    text: NonEmptyText
    at: AppDatetime
    # Only the assistant's messages carry the turn's intents and sources (F05 records them).
    intents: list[str] | None = None
    sources: list[str] | None = None

    @model_validator(mode="after")
    def _metadata_only_on_assistant(self) -> StoredMessage:
        if self.role is MessageRole.CUSTOMER and (self.intents or self.sources):
            raise ValueError("only assistant messages carry intents and sources")
        return self

    @model_serializer(mode="wrap")
    def _omit_absent_metadata(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        data = handler(self)
        return {key: value for key, value in data.items() if value is not None}


class MessagesFile(_PersistedModel):
    """`sessions/<id>.json`."""

    version: Literal[1] = FILE_FORMAT_VERSION
    session_id: str
    created_at: AppDatetime
    messages: list[StoredMessage]

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class SessionState(_PersistedModel):
    """`sessions/<id>.state.json`: only the `customer_id` of the verified customer is kept."""

    version: Literal[1] = FILE_FORMAT_VERSION
    verified_customer_id: PositiveId | None = None
    verified_at: AppDatetime | None = None
    # Wrong phones typed in this session; the rule that blocks at 3 is F07's.
    wrong_phone_attempts: Annotated[int, Field(strict=True, ge=0)] = 0
    verification_blocked: bool = Field(default=False, strict=True)
    pending_order_id: PositiveId | None = None
    pending_order_at: AppDatetime | None = None
    recent_product_ids: list[PositiveId] = Field(
        default_factory=list, max_length=RECENT_PRODUCTS_MAX
    )
    introduced: bool = Field(default=False, strict=True)

    @field_validator("recent_product_ids")
    @classmethod
    def _no_repeated_products(cls, value: list[int]) -> list[int]:
        if len(set(value)) != len(value):
            raise ValueError("recent_product_ids must not repeat a product")
        return value

    @model_validator(mode="after")
    def _date_times_go_with_their_ids(self) -> SessionState:
        if (self.verified_customer_id is None) != (self.verified_at is None):
            raise ValueError("verified_at is present if, and only if, there is a verified customer")
        if (self.pending_order_id is None) != (self.pending_order_at is None):
            raise ValueError(
                "pending_order_at is present if, and only if, there is a pending order"
            )
        return self

    def with_recent_product(self, product_id: int) -> SessionState:
        """Record a mentioned product: the latest three are kept, a repeat moves to the end."""
        recent = [other for other in self.recent_product_ids if other != product_id]
        recent.append(product_id)
        update = {"recent_product_ids": recent[-RECENT_PRODUCTS_MAX:]}
        return SessionState.model_validate(self.model_dump() | update)

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


class OrderAttemptRecord(_PersistedModel):
    wrong_attempts: Annotated[int, Field(strict=True, ge=1)]
    last_wrong_at: AppDatetime


class OrderAttemptsFile(_PersistedModel):
    """`order_attempts.json`: the wrong attempts per order, shared by every session."""

    version: Literal[1] = FILE_FORMAT_VERSION
    orders: dict[str, OrderAttemptRecord] = Field(default_factory=dict)

    @field_validator("orders")
    @classmethod
    def _keys_are_order_numbers(
        cls, value: dict[str, OrderAttemptRecord]
    ) -> dict[str, OrderAttemptRecord]:
        for key in value:
            if not (key.isascii() and key.isdecimal() and int(key) >= 1):
                raise ValueError("order keys must be positive integers in text")
        return value

    def to_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")


@dataclass(frozen=True)
class OrderAttempts:
    """What the counter reports for one order.

    `unreadable` is true when the counter file could not be read in this call (it was
    quarantined and the count restarted); F07 denies the level 2 view in that turn (Regra 9).
    """

    order_id: int
    wrong_attempts: int = 0
    last_wrong_at: datetime | None = None
    unreadable: bool = False
