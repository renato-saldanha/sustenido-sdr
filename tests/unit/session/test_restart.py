"""Resuming in a new process: session, window, state and the order counter (SVC-RESUME-01,
SVC-ORDER-ATTEMPTS-02). The first process ends before the second starts."""

from __future__ import annotations

import sys
from pathlib import Path

from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.errors import SessionNotFoundError
from sustenido_sdr.session.store import SessionStore
from tests.conftest import run_cli
from tests.unit.session.conftest import NOW, NOW_ISO

PRELUDE = """
import sys
from datetime import datetime
from pathlib import Path

from sustenido_sdr.clock import APP_TZ, FixedClock
from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.models import SessionState
from sustenido_sdr.session.store import SessionStore

history = Path(sys.argv[1])
clock = FixedClock(datetime(2026, 10, 31, 10, 0, tzinfo=APP_TZ))
"""

WRITE_SESSION = (
    PRELUDE
    + """
store = SessionStore(history, clock)
session_id = store.create_session()
for number in range(1, 16):
    store.append_turn(session_id, f"c{number}", f"m{number}")
state = SessionState(
    verified_customer_id=14,
    verified_at=clock.now(),
    pending_order_id=8,
    pending_order_at=clock.now(),
    introduced=True,
).with_recent_product(95)
store.save_state(session_id, state)
print(session_id)
"""
)

WRITE_ATTEMPTS = (
    PRELUDE
    + """
counter = OrderAttemptStore(history, clock)
for _ in range(3):
    counter.record_wrong(7)
"""
)


def _run(tmp_path: Path, code: str, history_dir: Path):
    result = run_cli(tmp_path, command=[sys.executable, "-c", code, str(history_dir)])
    assert result.returncode == 0, result.stderr
    return result


def test_session_resumed_in_new_process_keeps_window_and_state(
    tmp_path: Path, history_dir: Path, clock
) -> None:
    first = _run(tmp_path, WRITE_SESSION, history_dir)
    session_id = first.stdout.strip()

    store = SessionStore(history_dir, clock)
    assert store.require_session(session_id) == session_id
    context = store.context(session_id)
    assert [m.text for m in context] == [
        "c10", "m10", "c11", "m11", "c12", "m12", "c13", "m13", "c14", "m14", "c15", "m15",
    ]  # fmt: skip
    state = store.load_state(session_id)
    assert state.verified_customer_id == 14
    assert state.verified_at.isoformat() == NOW_ISO
    assert (state.pending_order_id, state.pending_order_at) == (8, NOW)
    assert state.recent_product_ids == [95]
    assert state.introduced is True
    # An ID this server never issued is still refused.
    try:
        store.require_session("aaaaaaaaaa")
    except SessionNotFoundError:
        pass
    else:
        raise AssertionError("aaaaaaaaaa must not be accepted")


def test_order_attempts_survive_new_process(tmp_path: Path, history_dir: Path, clock) -> None:
    _run(tmp_path, WRITE_ATTEMPTS, history_dir)
    seven = OrderAttemptStore(history_dir, clock).get(7)
    assert seven.wrong_attempts == 3
    assert seven.last_wrong_at == NOW
    assert seven.unreadable is False
