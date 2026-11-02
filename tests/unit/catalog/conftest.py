"""Fixtures of the catalog tests: the store loaded once from a copy of `data/` and the service."""

from __future__ import annotations

import shutil

import pytest

from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.store import DataStore, load_data_store
from tests.conftest import DATA_DIR
from tests.unit.catalog.helpers import UnusedIndex


@pytest.fixture(scope="session")
def store(tmp_path_factory: pytest.TempPathFactory) -> DataStore:
    """The real data, loaded once per session from a temporary copy (read-only)."""
    target = tmp_path_factory.mktemp("catalog-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return load_data_store(target)


@pytest.fixture(scope="module")
def service(store: DataStore) -> CatalogService:
    """The catalog service over the unchanged store."""
    return CatalogService(store, UnusedIndex())  # type: ignore[arg-type]
