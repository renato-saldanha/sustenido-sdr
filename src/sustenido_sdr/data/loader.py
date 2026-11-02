"""Read the 6 CSVs with pandas and turn them into clean, typed records (F02 spec §6).

Every column is read as text and converted explicitly: money as `Decimal` built from the text,
dates as `date`, stock as `int`. A row whose value is outside the domain is dropped with a
`discarded_row` issue that names the table, the id and the column, never the cell (the cell may
be personal data: Regras 11 and 14). Raw files are never edited (`.claude/rules/dados.md`).
"""

from __future__ import annotations

import io
import json
import logging
import re
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from types import MappingProxyType
from typing import Any, TypeVar

import pandas as pd

from sustenido_sdr.config import CSV_FILE_TEMPLATE, CSV_TABLES
from sustenido_sdr.data.models import (
    Availability,
    Category,
    DataLoadError,
    Order,
    OrderItem,
    OrderStatus,
    Product,
    ProductStatus,
    Promotion,
    QualityIssue,
)
from sustenido_sdr.data.phones import FULL_NUMBER_DIGITS, normalize_phone
from sustenido_sdr.startup import DATA_FILE_MESSAGE, UNICODE_REPLACEMENT_CHARACTER

logger = logging.getLogger(__name__)

EXPECTED_ROW_COUNTS: Mapping[str, int] = MappingProxyType(
    {
        "products": 65,
        "categories": 9,
        "promotions": 25,
        "customers": 50,
        "orders": 20,
        "order_items": 22,
    }
)
REQUIRED_COLUMNS: Mapping[str, tuple[str, ...]] = MappingProxyType(
    {
        "products": (
            "product_id",
            "price_brl",
            "name",
            "category_id",
            "description",
            "stock_quantity",
            "status",
            "specs",
        ),
        "categories": ("category_id", "name", "description"),
        "promotions": (
            "promotion_id",
            "product_id",
            "discount_percent",
            "description",
            "is_active",
        ),
        "customers": ("customer_id", "name", "phone", "email"),
        "orders": (
            "order_id",
            "customer_id",
            "order_date",
            "status",
            "total_brl",
            "payment_method",
            "tracking_code",
            "estimated_delivery",
            "notes",
        ),
        "order_items": ("order_id", "quantity", "product_id"),
    }
)
UNEXPECTED_FORMAT_MESSAGE = (
    "Arquivo de dados com formato inesperado: {name}. Confira o cabeçalho do arquivo."
)

CENT = Decimal("0.01")
MAX_INSTALLMENTS = 12

STATUS_LABELS: Mapping[OrderStatus, str] = MappingProxyType(
    {
        OrderStatus.DELIVERED: "entregue",
        OrderStatus.SHIPPED: "enviado",
        OrderStatus.CONFIRMED: "confirmado",
        OrderStatus.PENDING: "pendente",
        OrderStatus.CANCELLED: "cancelado",
    }
)
FIXED_PAYMENT_LABELS: Mapping[str, str] = MappingProxyType(
    {"pix": "PIX", "debit": "débito", "boleto": "boleto"}
)

_UNSIGNED_INTEGER = re.compile(r"[0-9]+")
_UNSIGNED_DECIMAL = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_CREDIT_PAYMENT = re.compile(r"credit_([0-9]{1,2})x")

# Order of the issues in the report: by code, then by table (F02 spec §6, Relatório de qualidade).
LOAD_CODE_ORDER = (
    "row_count_mismatch",
    "duplicate_id",
    "discarded_row",
    "broken_reference",
    "invalid_specs_json",
    "invalid_phone",
    "unknown_payment_method",
)


@dataclass(frozen=True)
class _CustomerRow:
    """Internal only: never returned by the store. Values stay out of `repr` (Regra 14)."""

    customer_id: int
    name: str = field(repr=False)
    phone: str | None = field(repr=False)
    email: str | None = field(repr=False)


@dataclass(frozen=True)
class LoadedData:
    """Everything the store needs, already cleaned."""

    rows_read: Mapping[str, int]
    categories: tuple[Category, ...]
    products: tuple[Product, ...]
    promotions: tuple[Promotion, ...]
    customers: tuple[_CustomerRow, ...]
    orders: tuple[Order, ...]
    # order_id -> customer_id, or None when the customer does not exist (no owner).
    order_customer: Mapping[int, int | None]
    issues: tuple[QualityIssue, ...]


@dataclass(frozen=True)
class _Event:
    """One thing that went wrong in a row; folded into `QualityIssue` at the end."""

    code: str
    table: str
    row_id: int | None = None
    column: str | None = None
    detail: str = ""


Rows = list[dict[str, str]]


def csv_paths_for(data_dir: Path) -> dict[str, Path]:
    return {table: data_dir / CSV_FILE_TEMPLATE.format(table=table) for table in CSV_TABLES}


# --- reading ---


def _read_table(table: str, path: Path) -> tuple[Rows, int]:
    """The rows of one CSV as stripped text, and how many were read."""
    # The failure is decided in the `except` and raised after it: the original exception
    # (a UnicodeDecodeError keeps the whole file) must not stay reachable (Regras 11 and 14).
    unreadable = False
    frame: pd.DataFrame | None = None
    try:
        text = path.read_bytes().decode("utf-8")
        if UNICODE_REPLACEMENT_CHARACTER in text:
            unreadable = True
        else:
            frame = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
            # A first row with more fields than the header makes pandas shift the extra leading
            # fields into the index and misalign every column: malformed, not "extra data".
            unreadable = not isinstance(frame.index, pd.RangeIndex)
    except (OSError, UnicodeDecodeError, ValueError, pd.errors.EmptyDataError) as error:
        # ParserError is a ValueError. Only the type goes to the log.
        logger.debug("Data file unreadable: %s (%s)", path.name, type(error).__name__)
        unreadable = True
    if unreadable or frame is None:
        raise DataLoadError(DATA_FILE_MESSAGE.format(name=path.name))
    frame.columns = [str(column).strip() for column in frame.columns]
    if any(column not in frame.columns for column in REQUIRED_COLUMNS[table]):
        raise DataLoadError(UNEXPECTED_FORMAT_MESSAGE.format(name=path.name))
    frame = frame.fillna("").apply(lambda column: column.str.strip())
    return frame.to_dict("records"), len(frame)


# --- conversions: each returns None when the text is outside the domain ---


def _parse_id(text: str) -> int | None:
    if not _UNSIGNED_INTEGER.fullmatch(text):
        return None
    value = int(text)
    return value if value > 0 else None


def _parse_count(text: str) -> int | None:
    return int(text) if _UNSIGNED_INTEGER.fullmatch(text) else None


def _parse_money(text: str) -> Decimal | None:
    if not _UNSIGNED_DECIMAL.fullmatch(text):
        return None
    return Decimal(text).quantize(CENT, rounding=ROUND_HALF_UP)


def _parse_percent(text: str) -> Decimal | None:
    if not _UNSIGNED_DECIMAL.fullmatch(text):
        return None
    value = Decimal(text)
    return value if 0 < value < 100 else None


def _parse_date(text: str) -> date | None:
    if not _ISO_DATE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


_EnumT = TypeVar("_EnumT", ProductStatus, OrderStatus)


def _parse_enum(kind: type[_EnumT], text: str) -> _EnumT | None:
    try:
        return kind(text)
    except ValueError:
        return None


def _scalar_text(value: object) -> str | None:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str | int | float):
        return str(value)
    return None


def _parse_specs(text: str) -> Mapping[str, str] | None:
    """A flat JSON object of scalars, as text; None when it is anything else."""
    try:
        parsed: Any = json.loads(text)
    except (ValueError, RecursionError):
        return None
    if not isinstance(parsed, dict):
        return None
    specs: dict[str, str] = {}
    for key, value in parsed.items():
        converted = _scalar_text(value)
        if converted is None:
            return None
        specs[str(key)] = converted
    return specs


def payment_label(method: str) -> str | None:
    """`pix` -> `PIX`, `credit_6x` -> `cartão de crédito em 6 vezes`; None when unknown."""
    if method in FIXED_PAYMENT_LABELS:
        return FIXED_PAYMENT_LABELS[method]
    credit = _CREDIT_PAYMENT.fullmatch(method)
    if credit is not None and 1 <= int(credit.group(1)) <= MAX_INSTALLMENTS:
        times = int(credit.group(1))
        return f"cartão de crédito em {times} {'vez' if times == 1 else 'vezes'}"
    return None


def availability_of(status: ProductStatus, stock_quantity: int) -> Availability:
    """Regra 3: only `active` with stock is available; `status` and stock never stand alone."""
    if status is ProductStatus.DISCONTINUED:
        return Availability.DISCONTINUED
    if status is ProductStatus.COMING_SOON:
        return Availability.COMING_SOON
    if stock_quantity > 0:
        return Availability.AVAILABLE
    return Availability.OUT_OF_STOCK


# --- row handling ---


def _keyed_rows(table: str, key_column: str, rows: Rows, events: list[_Event]) -> list[Any]:
    """Rows with a valid, unique key as `(key, row)`; the others become events."""
    keyed: list[tuple[int, dict[str, str]]] = []
    for row in rows:
        key = _parse_id(row[key_column])
        if key is None:
            events.append(_Event("discarded_row", table, None, key_column))
        else:
            keyed.append((key, row))
    counts = Counter(key for key, _ in keyed)
    for key in sorted(key for key, count in counts.items() if count > 1):
        events.append(_Event("duplicate_id", table, key))
    return [(key, row) for key, row in keyed if counts[key] == 1]


def _discard(events: list[_Event], table: str, key: int, column: str) -> None:
    events.append(_Event("discarded_row", table, key, column))


def _load_categories(rows: Rows, events: list[_Event]) -> dict[int, tuple[str, str]]:
    categories: dict[int, tuple[str, str]] = {}
    for key, row in _keyed_rows("categories", "category_id", rows, events):
        if not row["name"]:
            _discard(events, "categories", key, "name")
            continue
        categories[key] = (row["name"], row["description"])
    return categories


def _load_products(
    rows: Rows, categories: Mapping[int, tuple[str, str]], events: list[_Event]
) -> list[Product]:
    products: list[Product] = []
    for key, row in _keyed_rows("products", "product_id", rows, events):
        price = _parse_money(row["price_brl"])
        if price is None:
            _discard(events, "products", key, "price_brl")
            continue
        if not row["name"]:
            _discard(events, "products", key, "name")
            continue
        category_id = _parse_id(row["category_id"])
        if category_id is None:
            _discard(events, "products", key, "category_id")
            continue
        stock = _parse_count(row["stock_quantity"])
        if stock is None:
            _discard(events, "products", key, "stock_quantity")
            continue
        status = _parse_enum(ProductStatus, row["status"])
        if status is None:
            _discard(events, "products", key, "status")
            continue
        if category_id not in categories:
            events.append(
                _Event("broken_reference", "products", key, "category_id", "kept without category")
            )
        specs = _parse_specs(row["specs"])
        if specs is None:
            events.append(_Event("invalid_specs_json", "products", key, "specs"))
            specs = {}
        products.append(
            Product(
                product_id=key,
                name=row["name"],
                category_id=category_id,
                category_name=categories[category_id][0] if category_id in categories else None,
                description=row["description"],
                specs=MappingProxyType(specs),
                price=price,
                status=status,
                stock_quantity=stock,
                availability=availability_of(status, stock),
            )
        )
    return products


def _load_promotions(rows: Rows, product_ids: set[int], events: list[_Event]) -> list[Promotion]:
    promotions: list[Promotion] = []
    for key, row in _keyed_rows("promotions", "promotion_id", rows, events):
        product_id = _parse_id(row["product_id"])
        percent = _parse_percent(row["discount_percent"])
        if product_id is None:
            _discard(events, "promotions", key, "product_id")
        elif product_id not in product_ids:
            events.append(
                _Event("broken_reference", "promotions", key, "product_id", "row discarded")
            )
        elif percent is None:
            _discard(events, "promotions", key, "discount_percent")
        elif row["is_active"] not in ("0", "1"):
            # Never guess "active": an unreadable flag drops the row (Regra 5).
            _discard(events, "promotions", key, "is_active")
        else:
            promotions.append(
                Promotion(
                    promotion_id=key,
                    product_id=product_id,
                    discount_percent=percent,
                    description=row["description"],
                    is_active=row["is_active"] == "1",
                )
            )
    return promotions


def _load_customers(rows: Rows, events: list[_Event]) -> list[_CustomerRow]:
    customers: list[_CustomerRow] = []
    for key, row in _keyed_rows("customers", "customer_id", rows, events):
        if not row["name"]:
            _discard(events, "customers", key, "name")
            continue
        phone = normalize_phone(row["phone"])
        if phone is None or len(phone) != FULL_NUMBER_DIGITS:
            events.append(_Event("invalid_phone", "customers", key, "phone"))
            phone = None
        customers.append(
            _CustomerRow(
                customer_id=key,
                name=row["name"],
                phone=phone,
                email=row["email"].lower() or None,
            )
        )
    return customers


def _load_orders(
    rows: Rows, customer_ids: set[int], events: list[_Event]
) -> tuple[dict[int, Order], dict[int, int | None]]:
    orders: dict[int, Order] = {}
    order_customer: dict[int, int | None] = {}
    for key, row in _keyed_rows("orders", "order_id", rows, events):
        order_date = _parse_date(row["order_date"])
        if order_date is None:
            _discard(events, "orders", key, "order_date")
            continue
        status = _parse_enum(OrderStatus, row["status"])
        if status is None:
            _discard(events, "orders", key, "status")
            continue
        total = _parse_money(row["total_brl"])
        if total is None:
            _discard(events, "orders", key, "total_brl")
            continue
        delivery = _parse_date(row["estimated_delivery"]) if row["estimated_delivery"] else None
        if row["estimated_delivery"] and delivery is None:
            _discard(events, "orders", key, "estimated_delivery")
            continue
        customer_id = _parse_id(row["customer_id"])
        if customer_id is None or customer_id not in customer_ids:
            events.append(_Event("broken_reference", "orders", key, "customer_id", "kept"))
            customer_id = None
        label = payment_label(row["payment_method"])
        if label is None:
            events.append(_Event("unknown_payment_method", "orders", key, "payment_method"))
        order_customer[key] = customer_id
        orders[key] = Order(
            order_id=key,
            order_date=order_date,
            status=status,
            status_label=STATUS_LABELS[status],
            total=total,
            payment_method=row["payment_method"],
            payment_label=label,
            tracking_code=row["tracking_code"] or None,
            estimated_delivery=delivery,
            notes=row["notes"] or None,
            items=(),
        )
    return orders, order_customer


def _load_order_items(
    rows: Rows,
    orders: dict[int, Order],
    product_names: Mapping[int, str],
    events: list[_Event],
) -> dict[int, Order]:
    items: dict[int, list[OrderItem]] = {}
    for row in rows:
        order_id = _parse_id(row["order_id"])
        if order_id is None:
            events.append(_Event("discarded_row", "order_items", None, "order_id"))
            continue
        quantity = _parse_count(row["quantity"])
        product_id = _parse_id(row["product_id"])
        if order_id not in orders:
            events.append(
                _Event("broken_reference", "order_items", order_id, "order_id", "row discarded")
            )
        elif quantity is None or quantity < 1:
            _discard(events, "order_items", order_id, "quantity")
        elif product_id is None:
            _discard(events, "order_items", order_id, "product_id")
        else:
            if product_id not in product_names:
                events.append(
                    _Event("broken_reference", "order_items", order_id, "product_id", "kept")
                )
            items.setdefault(order_id, []).append(
                OrderItem(product_id, product_names.get(product_id), quantity)
            )
    return {
        order_id: replace(order, items=tuple(items.get(order_id, ())))
        for order_id, order in orders.items()
    }


# --- the issues ---

_ACTIONS: Mapping[tuple[str, str, str], str] = MappingProxyType(
    {
        ("products", "category_id", "kept without category"): (
            "category_id references no loaded category; rows kept without a category name"
        ),
        ("promotions", "product_id", "row discarded"): (
            "product_id references no loaded product; rows discarded"
        ),
        ("orders", "customer_id", "kept"): (
            "customer_id references no loaded customer; rows kept without an owner"
        ),
        ("order_items", "order_id", "row discarded"): (
            "order_id references no loaded order; rows discarded"
        ),
        ("order_items", "product_id", "kept"): (
            "product_id references no loaded product; rows kept without a product name"
        ),
    }
)


def _format_ids(ids: tuple[int, ...]) -> str:
    return ", ".join(str(item) for item in ids)


def _issue_from_group(code: str, table: str, column: str, detail: str, ids: tuple[int, ...]):
    listed = _format_ids(ids)
    if code == "duplicate_id":
        message = f"{table} ids {listed} are repeated; every row with those ids was discarded"
    elif code == "broken_reference":
        message = f"{table} ids {listed}: {_ACTIONS[(table, column, detail)]}"
    elif code == "invalid_specs_json":
        message = f"{table} ids {listed}: specs is not a JSON object of scalars; specs left empty"
    elif code == "invalid_phone":
        message = f"{table} ids {listed}: phone cannot be normalized; phone left empty"
    else:  # unknown_payment_method
        message = f"{table} ids {listed}: payment_method is not a known form of payment"
    return QualityIssue(code, table, ids, message)


def _build_issues(rows_read: Mapping[str, int], events: list[_Event]) -> tuple[QualityIssue, ...]:
    issues: list[QualityIssue] = []
    for code in LOAD_CODE_ORDER:
        for table in CSV_TABLES:
            if code == "row_count_mismatch":
                read, expected = rows_read[table], EXPECTED_ROW_COUNTS[table]
                if read != expected:
                    message = f"{table}: read {read} rows, expected {expected}"
                    issues.append(QualityIssue(code, table, (), message))
                continue
            selected = [e for e in events if e.code == code and e.table == table]
            if code == "discarded_row":
                for event in selected:
                    ids = () if event.row_id is None else (event.row_id,)
                    label = "row" if event.row_id is None else f"row {event.row_id}"
                    message = f"{table} {label} discarded: invalid {event.column}"
                    issues.append(QualityIssue(code, table, ids, message))
                continue
            groups: dict[tuple[str, str], list[int]] = {}
            for event in selected:
                key = (event.column or "", event.detail)
                groups.setdefault(key, []).append(event.row_id or 0)
            for (column, detail), ids in groups.items():
                issues.append(
                    _issue_from_group(code, table, column, detail, tuple(sorted(set(ids))))
                )
    return tuple(issues)


# --- entry point ---


def load_csv_data(data_dir: Path) -> LoadedData:
    """Read, convert and cross-check the 6 CSVs under `data_dir`.

    Raises `DataLoadError` for an unreadable file or a missing required column.
    """
    paths = csv_paths_for(data_dir)
    tables: dict[str, Rows] = {}
    rows_read: dict[str, int] = {}
    for table in CSV_TABLES:
        tables[table], rows_read[table] = _read_table(table, paths[table])

    events: list[_Event] = []
    categories = _load_categories(tables["categories"], events)
    products = _load_products(tables["products"], categories, events)
    product_names = {product.product_id: product.name for product in products}
    promotions = _load_promotions(tables["promotions"], set(product_names), events)
    customers = _load_customers(tables["customers"], events)
    orders, order_customer = _load_orders(
        tables["orders"], {c.customer_id for c in customers}, events
    )
    orders = _load_order_items(tables["order_items"], orders, product_names, events)

    counts = Counter(product.category_id for product in products)
    category_records = tuple(
        Category(category_id, name, description, counts[category_id])
        for category_id, (name, description) in sorted(categories.items())
    )
    loaded_counts = {
        "products": len(products),
        "categories": len(category_records),
        "promotions": len(promotions),
        "customers": len(customers),
        "orders": len(orders),
        "order_items": sum(len(order.items) for order in orders.values()),
    }
    logger.debug("Data loaded: %s", loaded_counts)
    return LoadedData(
        rows_read=MappingProxyType(rows_read),
        categories=category_records,
        products=tuple(sorted(products, key=lambda product: product.product_id)),
        promotions=tuple(sorted(promotions, key=lambda promotion: promotion.promotion_id)),
        customers=tuple(sorted(customers, key=lambda customer: customer.customer_id)),
        orders=tuple(orders[order_id] for order_id in sorted(orders)),
        order_customer=MappingProxyType(order_customer),
        issues=_build_issues(rows_read, events),
    )
