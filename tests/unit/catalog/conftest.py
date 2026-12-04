"""Fixtures of the catalog tests: the store loaded once from a copy of `data/`, the default
service (store plus an index built with the keyword double) and an isolated start-up registry."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest

from sustenido_sdr import startup
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.store import DataStore, get_data_store, load_data_store
from tests.conftest import DATA_DIR
from tests.unit.catalog.helpers import keyword_service

F01_CHECK_COUNT = 6


@pytest.fixture(scope="session")
def store_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/` made once per session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("catalog-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def store(store_dir: Path) -> DataStore:
    """The real data, loaded once per session from the copy (read-only)."""
    return load_data_store(store_dir)


@pytest.fixture(scope="module")
def service(store: DataStore) -> CatalogService:
    """The default catalog service: the unchanged store and an index with the keyword double."""
    return keyword_service(store)[0]


@pytest.fixture
def isolated_startup(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Only the F01 checks are registered and the process store has no cache."""
    monkeypatch.setattr(startup, "_REGISTRY", list(startup._REGISTRY[:F01_CHECK_COUNT]))
    get_data_store.cache_clear()
    yield
    get_data_store.cache_clear()
