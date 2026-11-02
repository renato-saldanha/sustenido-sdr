"""Fixtures of the agent tests (F05): the real components over a copy of `data/`, loaded once.

No LLM, no key and no network: the embeddings are the F01 double, the chat models are scripted
doubles, and nothing waits for real (the suite already runs close to its 60 s budget).
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from sustenido_sdr.data.store import DataStore, load_data_store
from sustenido_sdr.guardrails import Guardrails
from tests.conftest import DATA_DIR


@pytest.fixture(scope="session")
def data_dir_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`, made once per session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("agent-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def store(data_dir_copy: Path) -> DataStore:
    """The real data, loaded once per session from the copy (read-only)."""
    return load_data_store(data_dir_copy)


@pytest.fixture(scope="session")
def guardrails(store: DataStore) -> Guardrails:
    return Guardrails(store)
