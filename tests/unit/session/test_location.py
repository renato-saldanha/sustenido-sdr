"""The stores are assembled from the F01 settings and clock (SVC-LOCATION-*)."""

from __future__ import annotations

from pathlib import Path

import pytest

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.config import load_settings
from sustenido_sdr.session import build_order_attempt_store, build_session_store
from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.errors import HistoryWriteError
from sustenido_sdr.session.store import SessionStore
from tests.unit.session.conftest import tree


def test_default_history_dir_from_settings(
    isolated_env: Path, monkeypatch: pytest.MonkeyPatch, clock: FixedClock
) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    store = build_session_store(load_settings(env_file=None), clock)
    assert isinstance(store, SessionStore)
    assert tree(isolated_env) == []  # building writes nothing
    session_id = store.create_session()
    assert tree(isolated_env) == [
        ".history",
        ".history/sessions",
        f".history/sessions/{session_id}.json",
        f".history/sessions/{session_id}.state.json",
    ]


def test_history_dir_env_override(
    isolated_env: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
    clock: FixedClock,
) -> None:
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("HISTORY_DIR", str(elsewhere))
    counter = build_order_attempt_store(load_settings(env_file=None), clock)
    assert isinstance(counter, OrderAttemptStore)
    assert tree(elsewhere) == []
    counter.record_wrong(7)
    assert tree(elsewhere) == ["order_attempts.json"]
    assert not (isolated_env / ".history").exists()


def test_builders_pass_the_writer_through(isolated_env, monkeypatch, clock, failing_writer) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    settings = load_settings(env_file=None)
    store = build_session_store(settings, clock, writer=failing_writer)
    counter = build_order_attempt_store(settings, clock, writer=failing_writer)
    with pytest.raises(HistoryWriteError):
        store.create_session()
    with pytest.raises(HistoryWriteError):
        counter.record_wrong(7)
    assert failing_writer.calls == 2
