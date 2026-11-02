"""The time policy of the calls to Gemini (F05 spec §3 and §5; limites-criticos.md).

The clock and the wait are injected, so no test sleeps for real, except the hanging call, which
runs with short real times because a thread that never answers has to be abandoned by the clock.
"""

from __future__ import annotations

import threading
import time

import pytest

from sustenido_sdr.agent import calls
from sustenido_sdr.agent.calls import ModelCallPolicy, ModelUnavailableError
from sustenido_sdr.router import RouterUnavailableError


class FakeTime:
    """A monotonic clock that only moves when the policy waits."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.waits: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds


def policy_with(fake: FakeTime, **options: float | tuple[float, ...]) -> ModelCallPolicy:
    return ModelCallPolicy(monotonic=fake.monotonic, sleep=fake.sleep, **options)


class Counting:
    """An operation that fails with the given errors in order and then answers."""

    def __init__(self, *errors: Exception, answer: str = "ok") -> None:
        self.errors = list(errors)
        self.answer = answer
        self.calls = 0

    def __call__(self) -> str:
        self.calls += 1
        if self.errors:
            raise self.errors.pop(0)
        return self.answer


def test_default_times_are_the_ones_of_the_prd() -> None:
    assert calls.MODEL_CALL_TIMEOUT_SECONDS == 15.0
    assert calls.MODEL_RETRY_WAITS_SECONDS == (1.0, 2.0)
    assert calls.MESSAGE_DEADLINE_SECONDS == 45.0


def test_the_answer_of_the_first_attempt_is_returned_without_waiting() -> None:
    fake = FakeTime()
    policy = policy_with(fake)
    operation = Counting()

    result = policy.run(operation, deadline=policy.new_deadline())

    assert result == "ok"
    assert operation.calls == 1
    assert fake.waits == []


def test_policy_retries_with_waits_then_gives_up() -> None:
    fake = FakeTime()
    policy = policy_with(fake)
    started = fake.now
    operation = Counting(*[RouterUnavailableError() for _ in range(5)])

    with pytest.raises(ModelUnavailableError):
        policy.run(operation, deadline=policy.new_deadline())

    assert operation.calls == 3
    assert fake.waits == [1.0, 2.0]
    assert fake.now - started <= calls.MESSAGE_DEADLINE_SECONDS


def test_a_provider_failure_followed_by_an_answer_is_recovered() -> None:
    fake = FakeTime()
    policy = policy_with(fake)
    operation = Counting(RouterUnavailableError(), answer="second try")

    result = policy.run(operation, deadline=policy.new_deadline())

    assert result == "second try"
    assert operation.calls == 2
    assert fake.waits == [1.0]


def test_unexpected_error_is_not_retried() -> None:
    fake = FakeTime()
    policy = policy_with(fake)
    operation = Counting(ValueError("a bug of ours"))

    with pytest.raises(ValueError, match="a bug of ours"):
        policy.run(operation, deadline=policy.new_deadline())

    assert operation.calls == 1
    assert fake.waits == []


def test_policy_stops_before_a_wait_past_the_deadline() -> None:
    fake = FakeTime()
    policy = policy_with(fake, message_deadline=1.5)
    operation = Counting(*[RouterUnavailableError() for _ in range(5)])

    with pytest.raises(ModelUnavailableError):
        policy.run(operation, deadline=policy.new_deadline())

    # The first wait (1 s) fits in 1.5 s; the second (2 s) does not, so it never starts.
    assert fake.waits == [1.0]
    assert operation.calls == 2


def test_policy_does_not_call_when_the_deadline_has_already_passed() -> None:
    fake = FakeTime()
    policy = policy_with(fake)
    operation = Counting()
    deadline = policy.new_deadline()
    fake.now += calls.MESSAGE_DEADLINE_SECONDS + 1

    with pytest.raises(ModelUnavailableError):
        policy.run(operation, deadline=deadline)

    assert operation.calls == 0


def test_remaining_counts_down_to_zero() -> None:
    fake = FakeTime()
    policy = policy_with(fake)
    deadline = policy.new_deadline()

    assert policy.remaining(deadline) == calls.MESSAGE_DEADLINE_SECONDS
    fake.now += 10
    assert policy.remaining(deadline) == calls.MESSAGE_DEADLINE_SECONDS - 10
    fake.now += 100
    assert policy.remaining(deadline) == 0.0


def test_policy_times_out_a_hanging_call() -> None:
    gate = threading.Event()
    entered: list[int] = []

    def hangs() -> str:
        entered.append(1)
        gate.wait()
        return "too late"

    policy = ModelCallPolicy(call_timeout=0.2, retry_waits=(0.01, 0.02), message_deadline=2.0)
    started = time.monotonic()
    try:
        with pytest.raises(ModelUnavailableError):
            policy.run(hangs, deadline=policy.new_deadline())
        elapsed = time.monotonic() - started
    finally:
        gate.set()

    # Three attempts of 0.2 s and two short waits; never the 2 s of the message deadline.
    assert len(entered) == 3
    assert elapsed < 2.0


def test_the_error_of_the_provider_is_neither_cause_nor_context() -> None:
    """Regra 14: the provider error may hold the request, so it is dropped, not chained."""
    fake = FakeTime()
    policy = policy_with(fake)
    operation = Counting(*[RouterUnavailableError() for _ in range(5)])

    with pytest.raises(ModelUnavailableError) as raised:
        policy.run(operation, deadline=policy.new_deadline())

    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None


def test_the_log_names_the_error_type_and_never_its_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class SecretCarrying(RouterUnavailableError):
        def __init__(self) -> None:
            Exception.__init__(self, "carries sentinel-secret-text")

    fake = FakeTime()
    policy = policy_with(fake)
    operation = Counting(*[SecretCarrying() for _ in range(5)])

    with caplog.at_level("DEBUG"), pytest.raises(ModelUnavailableError):
        policy.run(operation, deadline=policy.new_deadline())

    assert "SecretCarrying" in caplog.text
    assert "sentinel-secret-text" not in caplog.text
