"""Fixtures of the order lookup tests (F07): the data loaded once and the raw CSV oracle.

Expected values come from the raw CSVs (read with `csv`, never with the code under test) and from
the PRD. No failure message prints a personal value: only the order number and the kind of data.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from sustenido_sdr.data.models import Order
from sustenido_sdr.data.store import DataStore, load_data_store
from tests.conftest import DATA_DIR
from tests.unit.data.helpers import Row, read_rows

ORDER_IDS = range(1, 21)


@pytest.fixture(scope="session")
def data_copy_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`, made once per test session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("orders-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def data_store(data_copy_dir: Path) -> DataStore:
    """The F02 store over the copy, loaded once: it is read-only, so the tests share it."""
    return load_data_store(data_copy_dir)


@pytest.fixture(scope="session")
def raw_orders(data_copy_dir: Path) -> dict[int, Row]:
    """The rows of the orders CSV of the copy, by order number."""
    return {int(row["order_id"]): row for row in read_rows(data_copy_dir, "orders")}


def order_of(data_store: DataStore, order_id: int) -> Order:
    order = data_store.get_order(order_id)
    assert order is not None, f"order {order_id} missing from the data"
    return order
