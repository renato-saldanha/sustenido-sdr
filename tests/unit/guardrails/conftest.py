"""Fixtures of the guardrails tests (F09): the data store loaded once from a copy of `data/`.

Expected values come from the PRD and the raw CSVs, never from the code under test.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from sustenido_sdr.data.store import DataStore, load_data_store
from tests.conftest import DATA_DIR


@pytest.fixture(scope="session")
def data_dir_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`, made once per session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("guardrails-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def store(data_dir_copy: Path) -> DataStore:
    """The real data, loaded once per session from the copy."""
    return load_data_store(data_dir_copy)
