"""Doubles of the agent tests (F05 spec §7): the chat models that fail or never answer, and the
clock that only moves when the policy waits. They stand at the edge of the system (the provider and
the clock), never inside the module under test.
"""

from __future__ import annotations

import threading
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage
from langchain_core.outputs import ChatResult
from pydantic import Field

# Text of the simulated provider errors: no log and no reply may ever carry it (Regra 14).
PROVIDER_ERROR_DETAIL = "provider-detail-sentinel"


class SimulatedProviderError(RuntimeError):
    """What an SDK would raise on an outage; its text stands for a request or a response body."""


class RaisingChatModel(BaseChatModel):
    """Raises on every call and counts them (contract External dependencies, SVC-UNAVAILABLE-01)."""

    calls: int = 0

    @property
    def _llm_type(self) -> str:
        return "raising-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        raise SimulatedProviderError(PROVIDER_ERROR_DETAIL)


class HangingChatModel(BaseChatModel):
    """Never answers until `release` is set (the fixture sets it at the end of the test)."""

    release: threading.Event = Field(default_factory=threading.Event)
    entered: list[int] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "hanging-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.entered.append(1)
        self.release.wait()
        raise SimulatedProviderError(PROVIDER_ERROR_DETAIL)


class FakeTime:
    """A monotonic clock that moves only when the policy waits, and records each wait."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.waits: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.now += seconds
