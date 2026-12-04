"""Optional LLM tracing with Langfuse (ADR-002; PRD §6 F16).

This module is the light half of the package: it never imports the Langfuse SDK or OpenTelemetry,
so a chat without the two keys, or in fake mode, does not pay for them. The heavy half
(`langfuse_tracer`, `masking`, `handler`) is imported by `build_tracer` only, which the `chat` calls
only when `Settings.tracing_enabled` (red zone, Regras 10, 11, 14 and 15).
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from langchain_core.callbacks import BaseCallbackHandler

    from sustenido_sdr.agent import AgentReply
    from sustenido_sdr.config import Settings

# The session in the trace: 16 hex digits of the SHA-256 of the ID, about 64 bits. The ID itself is
# a bearer key (F11, Regra 15) and never leaves the process.
SESSION_HASH_LENGTH = 16
# The `chat` waits at most this long for the traces still pending when it exits (limites-criticos).
TRACE_FLUSH_TIMEOUT_SECONDS = 5.0
TURN_TRACE_NAME = "chat-turn"


def session_hash(session_id: str) -> str:
    """The first 16 hexadecimal characters of the SHA-256 of the session ID (UTF-8)."""
    return hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:SESSION_HASH_LENGTH]


class TurnTrace(Protocol):
    """The open observation of one turn."""

    def finish(self, reply: AgentReply) -> None:
        """Put the input, the output and the numbers of the turn on the observation."""


class Tracer(Protocol):
    """What the `chat` needs from a tracer."""

    @property
    def callbacks(self) -> tuple[BaseCallbackHandler, ...]:
        """The LangChain handlers that record one generation per chat model call."""

    def turn(self, session_id: str) -> AbstractContextManager[TurnTrace]:
        """Open the observation of a turn; no exception crosses it, and the session is hashed."""

    def shutdown(self, timeout: float = TRACE_FLUSH_TIMEOUT_SECONDS) -> None:
        """Send what is pending, waiting at most `timeout` seconds. Never raises."""


TracerFactory = Callable[["Settings"], Tracer]


def build_tracer(settings: Settings) -> Tracer:
    """Import the SDK and build the Langfuse tracer; call it only with `tracing_enabled`."""
    from sustenido_sdr.tracing.langfuse_tracer import LangfuseTracer

    return LangfuseTracer(settings)


__all__ = [
    "SESSION_HASH_LENGTH",
    "TRACE_FLUSH_TIMEOUT_SECONDS",
    "TURN_TRACE_NAME",
    "Tracer",
    "TracerFactory",
    "TurnTrace",
    "build_tracer",
    "session_hash",
]
