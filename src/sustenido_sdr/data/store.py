"""The data store: exact, read-only queries over the cleaned CSVs (F02 spec §5).

The store is built once per process and handed to F06, F07 and F09. It has no operation that
lists customers or finds a customer or an order by name, phone or e-mail (Regra 11).
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType

from sustenido_sdr.data.loader import LoadedData, load_csv_data
from sustenido_sdr.data.models import Product, QualityReport
from sustenido_sdr.data.quality import build_quality_report, log_quality_report


class DataStore:
    """Immutable view of the loaded data; build it with `load_data_store`."""

    def __init__(self, data: LoadedData) -> None:
        self._products = {product.product_id: product for product in data.products}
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


def load_data_store(data_dir: Path) -> DataStore:
    """Read and clean the CSVs, log the quality report and return the store.

    Raises `DataLoadError` (message in Portuguese) for an unreadable file or missing column.
    """
    store = DataStore(load_csv_data(Path(data_dir)))
    log_quality_report(store.quality_report)
    return store
