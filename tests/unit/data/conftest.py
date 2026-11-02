"""Fixtures of the data layer tests: a store loaded once from a copy of `data/`."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from sustenido_sdr.data.store import DataStore, load_data_store
from tests.conftest import DATA_DIR


@pytest.fixture(scope="session")
def store(tmp_path_factory: pytest.TempPathFactory) -> DataStore:
    """The real data, loaded once per session from a temporary copy."""
    target = tmp_path_factory.mktemp("data-copy") / "data"
    shutil.copytree(DATA_DIR, target)
    return load_data_store(target)


@pytest.fixture
def data_dir(data_copy: Path) -> Path:
    """A fresh copy of `data/` that a test may vary."""
    return data_copy
