"""Types of the intent router (PRD §6 F04; F04 spec §6).

`PhoneNumber` keeps the digits private and shows only the masked form in `repr`, `str` and every
serialization, so a careless log or dump of a `RoutingResult` cannot leak the phone (Regra 10).
`RouterModelOutput` is the schema of what the model may say: it has no order number and no phone
field, and any such key the model returns is ignored (Regra 20: extraction by rule).
"""

from __future__ import annotations

import json
import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    GetCoreSchemaHandler,
    field_validator,
)
from pydantic_core import core_schema

MAX_INTENTS = 2
MAX_MODEL_INTENTS = 6
CLARIFICATION_MAX_CHARS = 200
PRODUCT_MAX_CHARS = 100
CATEGORY_MAX_CHARS = 60
ORDER_ID_MAX_DIGITS = 6
MAX_ORDER_ID = 10**ORDER_ID_MAX_DIGITS - 1
MAX_PRICE_LIMIT = Decimal("1000000")
MAX_MODEL_CALLS = 2
# Below this confidence the router asks one clarification question (PRD §6 F04).
CLARIFICATION_THRESHOLD = 0.6
PHONE_MIN_DIGITS = 9
PHONE_MAX_DIGITS = 11
AREA_CODE_DIGITS = 2
VISIBLE_PHONE_SUFFIX = 4
PHONE_MASK_STARS = "*****"
CENTS = Decimal("0.01")

_PRICE_TEXT = re.compile(r"\d{1,7}(?:[.,]\d{1,2})?")
_CODE_FENCE = re.compile(r"^\s*```[A-Za-z]*\s*(?P<body>.*?)\s*```\s*$", re.DOTALL)
_WHITESPACE = re.compile(r"\s+")


class Intent(StrEnum):
    PRODUCT = "product"
    POLICY = "policy"
    ORDER = "order"
    HUMAN = "human"
    OUT_OF_SCOPE = "out_of_scope"
    CHAT = "chat"


class PolicyTopic(StrEnum):
    HOURS = "hours"
    CONTACT = "contact"
    PAYMENT = "payment"
    RETURNS = "returns"
    SHIPPING = "shipping"
    WARRANTY = "warranty"
    CAMPAIGNS = "campaigns"
    PRIVACY = "privacy"
    OTHER = "other"


_ACCESSORY_LABELS = {
    "strings": "cordas",
    "picks": "palhetas",
    "cables": "cabos",
    "cases": "cases e capas",
    "pedals": "pedais",
    "amplifiers": "amplificadores",
    "tuners": "afinadores",
    "straps": "correias",
    "capos": "capotrastes",
    "drumsticks": "baquetas",
    "stands": "suportes",
    "other": "acessórios",
}


class AccessoryType(StrEnum):
    STRINGS = "strings"
    PICKS = "picks"
    CABLES = "cables"
    CASES = "cases"
    PEDALS = "pedals"
    AMPLIFIERS = "amplifiers"
    TUNERS = "tuners"
    STRAPS = "straps"
    CAPOS = "capos"
    DRUMSTICKS = "drumsticks"
    STANDS = "stands"
    OTHER = "other"

    @property
    def label(self) -> str:
        """The name shown to the customer, in Portuguese."""
        return _ACCESSORY_LABELS[self.value]


class Awaiting(StrEnum):
    """What the last message of Morgana asked for (given by the caller, F05)."""

    ORDER_ID = "order_id"
    PHONE = "phone"
    CLARIFICATION = "clarification"


class Role(StrEnum):
    CUSTOMER = "customer"
    ASSISTANT = "assistant"


class PhoneNumber:
    """A customer phone. Only `reveal_digits()` gives the digits; everything else is masked."""

    __slots__ = ("_digits",)

    def __init__(self, digits: str) -> None:
        if not digits.isascii() or not digits.isdigit():
            raise ValueError("phone must be digits only")
        if not PHONE_MIN_DIGITS <= len(digits) <= PHONE_MAX_DIGITS:
            raise ValueError("phone must have 9 to 11 digits")
        object.__setattr__(self, "_digits", digits)

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("PhoneNumber is immutable")

    def __delattr__(self, name: str) -> None:
        raise AttributeError("PhoneNumber is immutable")

    @property
    def masked(self) -> str:
        """`(67) *****-0123`, or `*****-0123` when there is no area code."""
        suffix = self._digits[-VISIBLE_PHONE_SUFFIX:]
        masked = f"{PHONE_MASK_STARS}-{suffix}"
        if len(self._digits) > PHONE_MIN_DIGITS:
            return f"({self._digits[:AREA_CODE_DIGITS]}) {masked}"
        return masked

    def reveal_digits(self) -> str:
        """Area code and number, without +55. Only the phone check (F07) should call this."""
        return self._digits

    def __repr__(self) -> str:
        return f"PhoneNumber({self.masked!r})"

    def __str__(self) -> str:
        return self.masked

    def __eq__(self, other: object) -> bool:
        return isinstance(other, PhoneNumber) and self._digits == other._digits

    def __hash__(self) -> int:
        return hash(self._digits)

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, memo: dict[int, Any]) -> Self:
        return self

    def __reduce__(self) -> str | tuple[Any, ...]:
        # Pickling would write the digits to disk (Regra 10).
        raise TypeError("PhoneNumber cannot be pickled")

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> core_schema.CoreSchema:
        return core_schema.is_instance_schema(
            cls,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda phone: phone.masked, return_schema=core_schema.str_schema()
            ),
        )


def _clean_text(value: object) -> object:
    """Trim the ends and collapse inner whitespace; blank text becomes `None`."""
    if isinstance(value, str):
        return _WHITESPACE.sub(" ", value).strip() or None
    return value


CleanText = Annotated[str | None, BeforeValidator(_clean_text)]


def _round_price(value: Decimal) -> Decimal:
    try:
        return value.quantize(CENTS, rounding=ROUND_HALF_UP)
    except InvalidOperation:  # NaN, infinity or too many digits: not a price
        raise ValueError("max_price_brl must be a finite price") from None


def _to_price(value: object) -> Decimal | None:
    """A price as `Decimal` with cents; numbers never go through `float` (Regra 4)."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("max_price_brl must be a number or a numeric text")
    if isinstance(value, Decimal):
        return _round_price(value)
    if isinstance(value, int):
        return _round_price(Decimal(value))
    if isinstance(value, float):
        return _round_price(Decimal(str(value)))
    if isinstance(value, str) and _PRICE_TEXT.fullmatch(value.strip()):
        return _round_price(Decimal(value.strip().replace(",", ".")))
    raise ValueError("max_price_brl must be a number or a numeric text")


def _check_price(price: Decimal | None) -> Decimal | None:
    if price is not None and not Decimal(0) < price <= MAX_PRICE_LIMIT:
        raise ValueError("max_price_brl must be above 0 and at most 1000000")
    return price


class HistoryMessage(BaseModel):
    """One message of the conversation window the caller sends (F11 stores it already masked)."""

    model_config = ConfigDict(frozen=True)

    role: Role
    text: str


class Entities(BaseModel):
    """What the message mentions: `order_id` and `phone` from rules, the rest from the model."""

    model_config = ConfigDict(frozen=True)

    product: CleanText = Field(default=None, max_length=PRODUCT_MAX_CHARS)
    category: CleanText = Field(default=None, max_length=CATEGORY_MAX_CHARS)
    max_price: Decimal | None = None
    order_id: int | None = Field(default=None, ge=1, le=MAX_ORDER_ID)
    phone: PhoneNumber | None = None
    policy_topic: PolicyTopic | None = None
    accessory_type: AccessoryType | None = None

    @field_validator("max_price", mode="before")
    @classmethod
    def _price(cls, value: object) -> Decimal | None:
        return _check_price(_to_price(value))


class RoutingResult(BaseModel):
    """The routing of one customer message."""

    model_config = ConfigDict(frozen=True)

    intents: tuple[Intent, ...] = Field(min_length=1, max_length=MAX_INTENTS)
    deferred_intents: tuple[Intent, ...] = ()
    confidence: float = Field(ge=0, le=1)
    entities: Entities
    needs_clarification: bool = False
    clarification_question: str | None = None
    proceeded_with_best_guess: bool = False
    fallback: bool = False
    model_calls: int = Field(ge=0, le=MAX_MODEL_CALLS)
    masked_message: str


def _confidence(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise ValueError("confidence must be a number")
    return float(value)


def _reject_constant(name: str) -> None:
    raise ValueError("NaN and infinity are not valid in the model output")


class RouterModelOutput(BaseModel):
    """What the model must return. Keys outside this schema (`order_id`, `phone`) are ignored."""

    model_config = ConfigDict(extra="ignore")

    intents: list[Intent] = Field(min_length=1, max_length=MAX_MODEL_INTENTS)
    confidence: float = Field(ge=0, le=1)
    product: CleanText = Field(default=None, max_length=PRODUCT_MAX_CHARS)
    category: CleanText = Field(default=None, max_length=CATEGORY_MAX_CHARS)
    max_price_brl: Decimal | None = None
    policy_topic: PolicyTopic | None = None
    accessory_type: AccessoryType | None = None
    clarification_question: CleanText = Field(default=None, max_length=CLARIFICATION_MAX_CHARS)

    @field_validator("confidence", mode="before")
    @classmethod
    def _number(cls, value: object) -> float:
        return _confidence(value)

    @field_validator("max_price_brl", mode="before")
    @classmethod
    def _price(cls, value: object) -> Decimal | None:
        return _check_price(_to_price(value))

    @field_validator("policy_topic", "accessory_type", mode="before")
    @classmethod
    def _blank_is_none(cls, value: object) -> object:
        return _clean_text(value)

    @classmethod
    def from_model_text(cls, text: str) -> Self:
        """Read the text the model returned (a code fence is allowed) and validate it.

        Raises `ValueError` (JSON or schema problem). Decimals are read as `Decimal`, never as
        `float`. The error text may hold part of the model output, so callers log only its type.
        """
        fenced = _CODE_FENCE.match(text)
        body = fenced["body"] if fenced else text
        try:
            data = json.loads(body, parse_float=Decimal, parse_constant=_reject_constant)
        except RecursionError:
            raise ValueError("model output is nested too deeply") from None
        return cls.model_validate(data)
