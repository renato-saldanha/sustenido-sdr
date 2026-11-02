"""Immutable records and enumerations returned by the data store (F02 spec §6).

Consumers never see a DataFrame and cannot change a record: dataclasses are frozen and `specs`
is a read-only mapping. No record carries customer data except `OrderOwner` (id and first name)
and `PersonalIdentifiers`, whose `repr` shows counts only (Regras 8, 11 and 14).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import StrEnum
from fractions import Fraction


class Availability(StrEnum):
    """What a customer may be told about a product (Regra 3)."""

    AVAILABLE = "available"
    OUT_OF_STOCK = "out_of_stock"
    DISCONTINUED = "discontinued"
    COMING_SOON = "coming_soon"


class ProductStatus(StrEnum):
    ACTIVE = "active"
    DISCONTINUED = "discontinued"
    COMING_SOON = "coming_soon"


class OrderStatus(StrEnum):
    DELIVERED = "delivered"
    SHIPPED = "shipped"
    CONFIRMED = "confirmed"
    PENDING = "pending"
    CANCELLED = "cancelled"


class DataLoadError(Exception):
    """The data cannot be loaded; `message` is ready to show to the user, in Portuguese."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class Category:
    category_id: int
    name: str
    description: str
    product_count: int

    @property
    def is_empty(self) -> bool:
        return self.product_count == 0


@dataclass(frozen=True)
class Product:
    product_id: int
    name: str
    category_id: int
    category_name: str | None
    description: str
    # A `MappingProxyType`: reading works, writing raises. Left out of the hash because mappings
    # are not hashable.
    specs: Mapping[str, str] = field(hash=False)
    price: Decimal
    status: ProductStatus
    stock_quantity: int
    availability: Availability


@dataclass(frozen=True)
class Promotion:
    promotion_id: int
    product_id: int
    discount_percent: Decimal
    description: str
    is_active: bool


@dataclass(frozen=True)
class ProductCandidate:
    product: Product
    # Matched query terms divided by the query terms, exact.
    adherence: Fraction


@dataclass(frozen=True)
class ProductSearchResult:
    match: Product | None
    candidates: tuple[ProductCandidate, ...]
    total: int


@dataclass(frozen=True)
class ProductFilterResult:
    products: tuple[Product, ...]
    categories: tuple[Category, ...]
    unknown_category: bool


@dataclass(frozen=True)
class OrderItem:
    product_id: int
    product_name: str | None
    quantity: int


@dataclass(frozen=True)
class Order:
    """An order without any customer data; the owner comes from `DataStore.order_owner`."""

    order_id: int
    order_date: date
    status: OrderStatus
    status_label: str
    # Straight from `total_brl`, never recomputed from the items (Regra 7).
    total: Decimal
    payment_method: str
    payment_label: str | None
    tracking_code: str | None
    estimated_delivery: date | None
    notes: str | None
    items: tuple[OrderItem, ...]


@dataclass(frozen=True)
class OrderOwner:
    customer_id: int
    first_name: str


@dataclass(frozen=True)
class CatalogVocabulary:
    product_names: tuple[str, ...]
    category_names: tuple[str, ...]
    empty_category_names: tuple[str, ...]
    category_synonyms: Mapping[str, tuple[int, ...]]


@dataclass(frozen=True, repr=False)
class PersonalIdentifiers:
    """Customer identifiers for leak detection (F09). Three unlinked sets: no id, no pairing."""

    full_names: frozenset[str]
    emails: frozenset[str]
    phones: frozenset[str]

    def __repr__(self) -> str:
        return (
            f"PersonalIdentifiers(full_names={len(self.full_names)}, "
            f"emails={len(self.emails)}, phones={len(self.phones)})"
        )

    __str__ = __repr__


@dataclass(frozen=True)
class QualityIssue:
    code: str
    table: str
    ids: tuple[int, ...]
    # English, no cell value and no personal data.
    message: str


@dataclass(frozen=True)
class QualityReport:
    issues: tuple[QualityIssue, ...]

    @property
    def warning_count(self) -> int:
        return len(self.issues)
