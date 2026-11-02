"""The data store: exact, read-only queries over the cleaned CSVs (F02 spec §5).

The store is built once per process and handed to F06, F07 and F09. It has no operation that
lists customers or finds a customer or an order by name, phone or e-mail (Regra 11).
"""

from __future__ import annotations

import threading
from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from types import MappingProxyType

from sustenido_sdr.config import CSV_TABLES, Settings
from sustenido_sdr.data.loader import LoadedData, load_csv_data
from sustenido_sdr.data.models import (
    Availability,
    CatalogVocabulary,
    Category,
    Order,
    OrderOwner,
    PersonalIdentifiers,
    Product,
    ProductFilterResult,
    ProductSearchResult,
    Promotion,
    QualityReport,
)
from sustenido_sdr.data.phones import normalize_phone, phones_match
from sustenido_sdr.data.quality import build_quality_report, log_quality_report
from sustenido_sdr.data.search import (
    CATEGORY_SYNONYMS,
    SEARCH_MAX_CANDIDATES,
    normalize_name,
    query_terms,
    rank_products,
)


class DataStore:
    """Immutable view of the loaded data; build it with `load_data_store`."""

    def __init__(self, data: LoadedData) -> None:
        self._products = {product.product_id: product for product in data.products}
        self._categories = {category.category_id: category for category in data.categories}
        self._promotions: dict[int, tuple[Promotion, ...]] = {}
        for product_id in {promotion.product_id for promotion in data.promotions}:
            self._promotions[product_id] = tuple(
                promotion for promotion in data.promotions if promotion.product_id == product_id
            )
        self._orders = {order.order_id: order for order in data.orders}
        self._order_customer = dict(data.order_customer)
        # Customer data stays private to the store: no public operation returns it (Regra 11).
        self._customers = {customer.customer_id: customer for customer in data.customers}
        self._counts: Mapping[str, int] = MappingProxyType(
            {
                "products": len(data.products),
                "categories": len(data.categories),
                "promotions": len(data.promotions),
                "customers": len(data.customers),
                "orders": len(data.orders),
                "order_items": sum(len(order.items) for order in data.orders),
            }
        )
        self._quality_report = build_quality_report(data)

    @property
    def counts(self) -> Mapping[str, int]:
        """Records kept per table, after the discards."""
        return self._counts

    @property
    def quality_report(self) -> QualityReport:
        return self._quality_report

    def products(self) -> tuple[Product, ...]:
        return tuple(self._products[product_id] for product_id in sorted(self._products))

    def get_product(self, product_id: int) -> Product | None:
        return self._products.get(product_id)

    # --- catalog ---

    def search_products(self, query: str) -> ProductSearchResult:
        """By name: up to 5 candidates and the total; `match` only when exactly one is 100%."""
        candidates = rank_products(query, self.products())
        perfect = [candidate for candidate in candidates if candidate.adherence == 1]
        match = perfect[0].product if len(perfect) == 1 else None
        return ProductSearchResult(
            match, tuple(candidates[:SEARCH_MAX_CANDIDATES]), len(candidates)
        )

    def categories(self) -> tuple[Category, ...]:
        return tuple(self._categories[category_id] for category_id in sorted(self._categories))

    def resolve_category(self, text: str) -> tuple[Category, ...]:
        """Categories by full name or synonym, by id; empty when the text matches none."""
        normalized = normalize_name(text)
        by_name = tuple(c for c in self.categories() if normalize_name(c.name) == normalized)
        if by_name:
            return by_name
        wanted = {
            category_id
            for term in query_terms(text)
            for category_id in CATEGORY_SYNONYMS.get(term, ())
        }
        return tuple(c for c in self.categories() if c.category_id in wanted)

    def filter_products(
        self,
        *,
        category: int | str | None = None,
        min_price: Decimal | None = None,
        max_price: Decimal | None = None,
        availability: Availability | None = None,
    ) -> ProductFilterResult:
        """Products that pass every filter, by table price (inclusive bounds) and then id."""
        categories: tuple[Category, ...] = ()
        unknown_category = False
        if isinstance(category, int):
            found = self._categories.get(category)
            categories = (found,) if found is not None else ()
        elif isinstance(category, str):
            categories = self.resolve_category(category)
        if category is not None and not categories:
            unknown_category = True
        selected = [
            product
            for product in self.products()
            if (category is None or product.category_id in {c.category_id for c in categories})
            and (min_price is None or product.price >= min_price)
            and (max_price is None or product.price <= max_price)
            and (availability is None or product.availability is availability)
        ]
        selected.sort(key=lambda product: (product.price, product.product_id))
        return ProductFilterResult(tuple(selected), categories, unknown_category)

    def catalog_vocabulary(self) -> CatalogVocabulary:
        categories = self.categories()
        return CatalogVocabulary(
            product_names=tuple(product.name for product in self.products()),
            category_names=tuple(category.name for category in categories),
            empty_category_names=tuple(c.name for c in categories if c.is_empty),
            category_synonyms=CATEGORY_SYNONYMS,
        )

    # --- promotions ---

    def promotions_for(self, product_id: int) -> tuple[Promotion, ...]:
        """Active promotions first, then by percentage (highest first) and id."""
        promotions = self._promotions.get(product_id, ())
        return tuple(
            sorted(
                promotions,
                key=lambda p: (not p.is_active, -p.discount_percent, p.promotion_id),
            )
        )

    def active_promotion(self, product_id: int) -> Promotion | None:
        """The active promotion with the highest percentage; never stacked (Regra 5)."""
        for promotion in self.promotions_for(product_id):
            if promotion.is_active:
                return promotion
        return None

    def active_promotions(self) -> tuple[Promotion, ...]:
        """One per product (the one in force), by promotion id."""
        in_force = (self.active_promotion(product_id) for product_id in self._promotions)
        return tuple(sorted((p for p in in_force if p is not None), key=lambda p: p.promotion_id))

    # --- orders and customers ---

    def get_order(self, order_id: int) -> Order | None:
        """The order with its items and no customer data; the total is `total_brl` (Regra 7)."""
        return self._orders.get(order_id)

    def order_owner(self, order_id: int) -> OrderOwner | None:
        """Only the owner's id and first name (Regra 8)."""
        customer_id = self._order_customer.get(order_id)
        customer = None if customer_id is None else self._customers.get(customer_id)
        if customer is None:
            return None
        return OrderOwner(customer.customer_id, customer.name.split()[0])

    def phone_matches(self, customer_id: int, phone: str) -> bool:
        """Whether the phone given is the registered one of this customer.

        It never reveals whose phone it is: the answer is only yes or no (Regras 8 and 11).
        """
        customer = self._customers.get(customer_id)
        if customer is None:
            return False
        return phones_match(customer.phone, normalize_phone(phone))

    def personal_identifiers(self) -> PersonalIdentifiers:
        """Three unlinked sets, for the output filter to recognize a leak (F09).

        Red zone (Regras 8, 10, 11 and 14). Only the F09 output filter may call this: it
        matches the sets against the reply and discards them at once. The values returned are
        customer personal data (full names, e-mails, phones) and must never reach a log, the
        model (prompt or fact block), a reply, a file, the history or the session state. The
        `repr` and `str` of the result show counts only, so an accidental print or log line
        does not leak, but that is a safety net, not permission to pass the object around.
        """
        customers = self._customers.values()
        return PersonalIdentifiers(
            full_names=frozenset(customer.name for customer in customers),
            emails=frozenset(c.email for c in customers if c.email is not None),
            phones=frozenset(c.phone for c in customers if c.phone is not None),
        )


def record_source(table: str, key: int) -> str:
    """Origin of a fact for the fact contract, e.g. `products.csv:95` (`order_items`: order id)."""
    if table not in CSV_TABLES:
        raise ValueError(f"unknown table: {table!r}")
    return f"{table}.csv:{key}"


def load_data_store(data_dir: Path) -> DataStore:
    """Read and clean the CSVs, log the quality report and return the store.

    Raises `DataLoadError` (message in Portuguese) for an unreadable file or missing column.
    """
    store = DataStore(load_csv_data(Path(data_dir)))
    log_quality_report(store.quality_report)
    return store


_STORES: dict[Path, DataStore] = {}
_STORES_LOCK = threading.Lock()


def get_data_store(settings: Settings) -> DataStore:
    """The process-wide store: loaded on the first call, the same instance afterwards.

    The key is the resolved `data_dir`, so the start-up check and the API `lifespan` (F12) share
    one load and the CSVs are never read again while the process runs.
    """
    key = Path(settings.data_dir).resolve()
    with _STORES_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = load_data_store(settings.data_dir)
            _STORES[key] = store
        return store


def _clear_store_cache() -> None:
    with _STORES_LOCK:
        _STORES.clear()


# Tests clear the cache when they switch folders; same name as `functools.lru_cache`.
get_data_store.cache_clear = _clear_store_cache  # type: ignore[attr-defined]
