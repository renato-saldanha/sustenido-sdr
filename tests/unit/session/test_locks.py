"""Turn lock per session: serialization, bounded wait, async form (SVC-LOCK-*)."""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable

import pytest

from sustenido_sdr.session.errors import SessionBusyError
from sustenido_sdr.session.locks import SESSION_LOCK_TIMEOUT_SECONDS, KeyedLocks, SessionLocks
from tests.unit.session.conftest import messages_path, read_raw, state_path

WAIT = 5.0
SHORT = 0.2


def wait_until(condition: Callable[[], bool], timeout: float = WAIT) -> bool:
    """Poll with an event wait (no sleep) until the condition holds."""
    pause = threading.Event()
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        pause.wait(0.002)
    return condition()


@pytest.fixture
def locks() -> SessionLocks:
    return SessionLocks()


class Holder:
    """A thread that holds the lock of a session until told to let go."""

    def __init__(self, locks: SessionLocks, session_id: str) -> None:
        self.release = threading.Event()
        self._holding = threading.Event()

        def run() -> None:
            with locks.hold(session_id, WAIT):
                self._holding.set()
                self.release.wait(WAIT * 2)

        self._thread = threading.Thread(target=run)

    def __enter__(self) -> Holder:
        self._thread.start()
        assert self._holding.wait(WAIT)
        return self

    def __exit__(self, *exc: object) -> None:
        self.release.set()
        self._thread.join(WAIT)


def test_default_timeout_is_the_message_budget() -> None:
    assert SESSION_LOCK_TIMEOUT_SECONDS == 45


def test_same_session_turns_are_serialized(store, session_id, locks, history_dir) -> None:
    intervals: dict[str, tuple[float, float]] = {}
    first_inside = threading.Event()
    release_first = threading.Event()
    seen_by_second: list[str] = []

    def first() -> None:
        with locks.hold(session_id, WAIT):
            start = time.monotonic()
            first_inside.set()
            assert release_first.wait(WAIT)
            store.append_turn(session_id, "a1", "a2")
            intervals["first"] = (start, time.monotonic())

    def second() -> None:
        assert first_inside.wait(WAIT)
        with locks.hold(session_id, WAIT):
            start = time.monotonic()
            seen_by_second.extend(m.text for m in store.context(session_id))
            store.append_turn(session_id, "b1", "b2")
            intervals["second"] = (start, time.monotonic())

    threads = [threading.Thread(target=first), threading.Thread(target=second)]
    for thread in threads:
        thread.start()
    assert first_inside.wait(WAIT)
    # Release the first one only after the second has asked for the lock.
    assert wait_until(lambda: locks.active(session_id) == 2)
    release_first.set()
    for thread in threads:
        thread.join(WAIT)

    assert intervals["first"][1] <= intervals["second"][0]
    assert seen_by_second == ["a1", "a2"]
    stored = read_raw(messages_path(history_dir, session_id))["messages"]
    assert [m["text"] for m in stored] == ["a1", "a2", "b1", "b2"]
    assert read_raw(state_path(history_dir, session_id))["version"] == 1


@pytest.mark.timing
def test_waiting_beyond_timeout_raises_busy(locks) -> None:
    with Holder(locks, "sess1"):
        started = time.monotonic()
        with pytest.raises(SessionBusyError) as raised, locks.hold("sess1", SHORT):
            pytest.fail("the lock should not be granted")
        assert raised.value.code == "SESSION_BUSY"
        assert time.monotonic() - started < 2


def test_lock_free_again_after_release(locks) -> None:
    with Holder(locks, "sess1"), pytest.raises(SessionBusyError), locks.hold("sess1", SHORT):
        pass
    with locks.hold("sess1", SHORT):
        pass


def test_other_session_not_blocked(locks) -> None:
    with Holder(locks, "sess1"), locks.hold("sess2", SHORT):
        pass


def test_lock_is_not_reentrant(locks) -> None:
    with locks.hold("sess1", SHORT), pytest.raises(SessionBusyError), locks.hold("sess1", SHORT):
        pass


def test_lock_released_when_the_body_raises(locks) -> None:
    with pytest.raises(RuntimeError), locks.hold("sess1", SHORT):
        raise RuntimeError("turn failed")
    with locks.hold("sess1", SHORT):
        pass


def test_async_hold_shares_lock_and_keeps_loop_responsive(locks) -> None:
    ticks: list[int] = []

    async def ticker() -> None:
        while True:
            ticks.append(1)
            await asyncio.sleep(0.01)

    async def scenario() -> None:
        task = asyncio.create_task(ticker())
        with pytest.raises(SessionBusyError) as raised:
            async with locks.ahold("sess1", SHORT):
                pytest.fail("the lock should not be granted")
        assert raised.value.code == "SESSION_BUSY"
        task.cancel()

    with Holder(locks, "sess1"):
        asyncio.run(scenario())
    assert len(ticks) >= 3


def test_async_hold_acquires_and_releases(locks) -> None:
    async def scenario() -> None:
        async with locks.ahold("sess1", SHORT):
            assert locks.active("sess1") == 1
        async with locks.ahold("sess1", SHORT):
            pass

    asyncio.run(scenario())
    assert len(locks) == 0


def test_async_cancel_while_waiting_does_not_leak_the_lock(locks) -> None:
    async def scenario() -> None:
        async def waiter() -> None:
            async with locks.ahold("sess1", WAIT):
                pytest.fail("cancelled before the lock was granted")

        task = asyncio.create_task(waiter())
        for _ in range(500):
            if locks.active("sess1") == 2:
                break
            await asyncio.sleep(0.002)
        assert locks.active("sess1") == 2
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    holder = Holder(locks, "sess1")
    with holder:
        asyncio.run(scenario())
        holder.release.set()
        # The thread that was waiting gets the lock and gives it back at once.
        assert wait_until(lambda: len(locks) == 0)
    with locks.hold("sess1", SHORT):
        pass


def test_idle_entries_are_discarded(locks) -> None:
    for number in range(20):
        with locks.hold(f"sess{number}", SHORT):
            assert len(locks) >= 1
    assert len(locks) == 0
    with Holder(locks, "sess1"):
        with pytest.raises(SessionBusyError), locks.hold("sess1", 0.05):
            pass
        assert locks.active("sess1") == 1
    assert wait_until(lambda: len(locks) == 0)


def test_keyed_locks_zero_timeout_does_not_block() -> None:
    keyed = KeyedLocks()
    assert keyed.acquire("k", 0) is True
    assert keyed.acquire("k", 0) is False
    keyed.release("k")
    assert len(keyed) == 0
