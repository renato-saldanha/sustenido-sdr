"""Data quality report: load warnings plus the known domain anomalies (F02 spec §6).

One WARNING line per item, in English like every log line, with a stable code, the table and
the ids. Never a cell value: customers are personal data (Regras 11 and 14).
"""

from __future__ import annotations

import logging
from collections import defaultdict
from decimal import Decimal

from sustenido_sdr.data.loader import LoadedData
from sustenido_sdr.data.models import ProductStatus, QualityIssue, QualityReport

logger = logging.getLogger(__name__)


def _ids_text(ids: tuple[int, ...]) -> str:
    return ", ".join(str(item) for item in ids)


def _order_total_mismatch(data: LoadedData) -> QualityIssue | None:
    prices = {product.product_id: product.price for product in data.products}
    ids: list[int] = []
    for order in data.orders:
        if not order.items or any(item.product_id not in prices for item in order.items):
            continue
        items_total = sum((prices[i.product_id] * i.quantity for i in order.items), Decimal(0))
        if items_total != order.total:
            ids.append(order.order_id)
    if not ids:
        return None
    message = (
        f"orders {_ids_text(tuple(ids))}: total_brl differs from the sum of the items at the "
        "current list price; total_brl is kept (Regra 7)"
    )
    return QualityIssue("order_total_mismatch", "orders", tuple(ids), message)


def _status_stock_conflict(data: LoadedData) -> QualityIssue | None:
    ids = tuple(
        product.product_id
        for product in data.products
        if (product.status is ProductStatus.ACTIVE and product.stock_quantity == 0)
        or (product.status is not ProductStatus.ACTIVE and product.stock_quantity > 0)
    )
    if not ids:
        return None
    message = (
        f"products {_ids_text(ids)}: status and stock_quantity contradict each other; "
        "availability follows the status (Regra 3)"
    )
    return QualityIssue("status_stock_conflict", "products", ids, message)


def _order_with_coming_soon_product(data: LoadedData) -> QualityIssue | None:
    coming_soon = {p.product_id for p in data.products if p.status is ProductStatus.COMING_SOON}
    ids: list[int] = []
    products: set[int] = set()
    for order in data.orders:
        found = {item.product_id for item in order.items} & coming_soon
        if found:
            ids.append(order.order_id)
            products |= found
    if not ids:
        return None
    message = (
        f"orders {_ids_text(tuple(ids))} include coming_soon products "
        f"(products {_ids_text(tuple(sorted(products)))})"
    )
    return QualityIssue("order_with_coming_soon_product", "orders", tuple(ids), message)


def _empty_category(data: LoadedData) -> QualityIssue | None:
    ids = tuple(category.category_id for category in data.categories if category.is_empty)
    if not ids:
        return None
    return QualityIssue(
        "empty_category", "categories", ids, f"categories {_ids_text(ids)} have no products"
    )


def _active_promotions(data: LoadedData) -> QualityIssue:
    active = [promotion for promotion in data.promotions if promotion.is_active]
    products = tuple(dict.fromkeys(promotion.product_id for promotion in active))
    message = (
        f"{len(active)} of {len(data.promotions)} promotions are active "
        f"(products {_ids_text(products)})"
    )
    return QualityIssue("active_promotions", "promotions", products, message)


def _duplicate_email(data: LoadedData) -> QualityIssue | None:
    by_email: defaultdict[str, list[int]] = defaultdict(list)
    for customer in data.customers:
        if customer.email is not None:
            by_email[customer.email].append(customer.customer_id)
    ids = tuple(sorted(i for group in by_email.values() if len(group) > 1 for i in group))
    if not ids:
        return None
    message = f"customers {_ids_text(ids)} share an e-mail address"
    return QualityIssue("duplicate_email", "customers", ids, message)


def build_quality_report(data: LoadedData) -> QualityReport:
    """Load warnings first, then the domain anomalies, each group in the documented order."""
    domain = (
        _order_total_mismatch(data),
        _status_stock_conflict(data),
        _order_with_coming_soon_product(data),
        _empty_category(data),
        _active_promotions(data),
        _duplicate_email(data),
    )
    return QualityReport((*data.issues, *(issue for issue in domain if issue is not None)))


def log_quality_report(report: QualityReport) -> None:
    for issue in report.issues:
        logger.warning("Data quality [%s]: %s", issue.code, issue.message)
