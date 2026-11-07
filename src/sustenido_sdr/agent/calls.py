"""Time policy of the calls to Gemini (PRD §6 F05; F05 spec §3 and §5).

Each operation that talks to the model (routing, the product and policy handlers, the writing and
the rewriting) runs on a daemon thread that is waited for up to 15 s. A provider failure or a
timeout is tried again up to twice, after 1 s and 2 s, all inside the 45 s of the message, which
begin before the session lock. `build_chat_model` (F01) takes no timeout and the LangChain
embeddings have none per call, so the thread with a deadline is the pattern the F03 and F06 checks
already use. A call left hanging keeps running in the background and its result is dropped.

Only the failures of the provider are tried again; anything else is a bug of ours and propagates at
once. When the policy gives up it raises `ModelUnavailableError` with no cause and no context: the
provider error may hold the request (Regra 14), so the log gets only its type.
"""

from __future__ import annotations

import contextvars
import logging
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TypeVar

from sustenido_sdr.catalog.index import ProductIndexError
from sustenido_sdr.policies import EmbeddingError
from sustenido_sdr.router import RouterUnavailableError

# Limits of limites-criticos.md (PRD §6 F05): per call, between tries and per message.
MODEL_CALL_TIMEOUT_SECONDS = 15.0
MODEL_RETRY_WAITS_SECONDS = (1.0, 2.0)
MESSAGE_DEADLINE_SECONDS = 45.0

UNAVAILABLE_MESSAGE = "The model did not answer inside the time policy."
TIMEOUT_LABEL = "timeout"

T = TypeVar("T")

logger = logging.getLogger(__name__)


def error_frames(error: BaseException) -> str:
    """The code frames of an error (file, line and function), never its text or the source lines.

    The text of an SDK error can carry the request, and a source line can carry the message of
    the `raise`, so a log gets the frames in this form only (Regra 14).
    """
    frames = traceback.extract_tb(error.__traceback__)
    return "\n".join(f"  {Path(f.filename).name}:{f.lineno} in {f.name}" for f in frames)


class ModelCallFailure(Exception):
    """A failure of a model call the policy tries again (the writer raises a subclass)."""


class ModelUnavailableError(Exception):
    """The tries, the wait or the deadline of the message ran out. The message is fixed."""

    def __init__(self) -> None:
        super().__init__(UNAVAILABLE_MESSAGE)


# The typed failures of the provider: the router, the product index and the policy search of F04,
# F06 and F03 already wrap the SDK error in these, and the writer in a `ModelCallFailure`.
PROVIDER_FAILURES: tuple[type[Exception], ...] = (
    ModelCallFailure,
    RouterUnavailableError,
    ProductIndexError,
    EmbeddingError,
)


@dataclass
class _Attempt:
    finished: bool = False
    value: object = None
    error: Exception | None = None


class ModelCallPolicy:
    """Runs an operation under the timeout, the tries and the deadline of the message."""

    def __init__(
        self,
        *,
        call_timeout: float = MODEL_CALL_TIMEOUT_SECONDS,
        retry_waits: tuple[float, ...] = MODEL_RETRY_WAITS_SECONDS,
        message_deadline: float = MESSAGE_DEADLINE_SECONDS,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        provider_failures: tuple[type[Exception], ...] = PROVIDER_FAILURES,
    ) -> None:
        self._call_timeout = call_timeout
        self._retry_waits = retry_waits
        self._message_deadline = message_deadline
        self._monotonic = monotonic
        self._sleep = sleep
        self._provider_failures = provider_failures

    def new_deadline(self) -> float:
        """The instant, on the policy clock, at which the message runs out of time."""
        return self._monotonic() + self._message_deadline

    def remaining(self, deadline: float) -> float:
        """The seconds left until the deadline, never below zero."""
        return max(0.0, deadline - self._monotonic())

    def run(self, operation: Callable[[], T], *, deadline: float) -> T:
        """The result of the operation, or `ModelUnavailableError` when the policy gives up.

        An exception that is not a provider failure propagates after the first try.
        """
        tries = len(self._retry_waits) + 1
        for number in range(tries):
            remaining = deadline - self._monotonic()
            if remaining <= 0:
                logger.warning("Model call not made: the message deadline has passed")
                break
            attempt = self._attempt(operation, min(self._call_timeout, remaining))
            if attempt.error is not None and not isinstance(attempt.error, self._provider_failures):
                raise attempt.error
            if attempt.finished and attempt.error is None:
                return attempt.value  # type: ignore[return-value]  # set by `operation()`
            # Only the type of the error: its text may carry the request (Regra 14).
            reason = TIMEOUT_LABEL if attempt.error is None else type(attempt.error).__name__
            logger.warning("Model call failed (%s), try %d of %d", reason, number + 1, tries)
            if number == tries - 1:
                break
            wait = self._retry_waits[number]
            if deadline - self._monotonic() <= wait:
                logger.warning("Model call given up: no time left for the next wait")
                break
            self._sleep(wait)
        logger.warning("Model call unavailable: the tries or the deadline ran out")
        raise ModelUnavailableError

    @staticmethod
    def _attempt(operation: Callable[[], T], timeout: float) -> _Attempt:
        attempt = _Attempt()
        context = contextvars.copy_context()

        def work() -> None:
            try:
                attempt.value = context.run(operation)
                attempt.finished = True
            except Exception as error:  # noqa: BLE001 - handed to the caller thread, which decides
                attempt.error = error

        thread = threading.Thread(target=work, name="model-call", daemon=True)
        thread.start()
        thread.join(timeout)
        if thread.is_alive():
            # Dropped: the thread may still finish, and it only writes into this attempt.
            return _Attempt()
        return attempt
