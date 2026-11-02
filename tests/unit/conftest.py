"""Fixtures of the flat test modules of `tests/unit`: the chat runner of the CLI (F13).

The agent fixtures (real components over a copy of `data/`, scripted chat doubles) are the ones of
`tests/unit/agent/conftest.py`, made visible here; the chat tests run the real agent, not a mock.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.unit.agent.conftest import (  # noqa: F401 - re-exported fixtures
    catalog,
    data_dir_copy,
    guardrails,
    harness,
    isolated_startup,
    make_harness,
    manual,
    policy_index,
    store,
)
from tests.unit.chat_support import ChatRunner


@pytest.fixture
def chat(
    harness,  # noqa: F811 - the fixture imported above
    data_dir_copy: Path,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> ChatRunner:
    """The chat runner over the default agent of the contract (Saturday 10:00, store open)."""
    return ChatRunner(harness, data_dir_copy, monkeypatch, capsys)
