"""Types of the agent (F05 spec §6): the reply of one turn and the start of a session.

Both are immutable. `AgentReply.customer_text` is the customer's message with the phone masked, the
only form of it that may go to a recorded screen, a file or a log (Regra 10).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sustenido_sdr.guardrails import GuardStatus
from sustenido_sdr.router.models import Intent
from sustenido_sdr.session.models import StoredMessage


class ReplyStatus(StrEnum):
    ANSWERED = "answered"
    # The model did not answer in time: the reply is the instability message (HTTP 503 in F12).
    UNAVAILABLE = "unavailable"


class Source(StrEnum):
    """Where the content of a reply came from, in the order of the parts that carried it."""

    DATA = "data"
    POLICY = "policy"
    ORDER = "order"
    HANDOFF = "handoff"
    SCOPE = "scope"


@dataclass(frozen=True)
class TurnStats:
    """The numbers of one turn: the same ones as the `Turn ...` log line (F16 spec §3)."""

    guard: GuardStatus
    # Calls to the chat models: the routing (and its retry), the draft and the regeneration.
    model_calls: int
    duration_ms: int


@dataclass(frozen=True)
class AgentReply:
    session_id: str
    # The final text, after the guard step of F09; shown without rewriting.
    text: str
    # The intents F04 attended; empty when the routing did not happen.
    intents: tuple[Intent, ...]
    sources: tuple[Source, ...]
    customer_text: str
    status: ReplyStatus
    stats: TurnStats


@dataclass(frozen=True)
class SessionStart:
    session_id: str
    # Empty in a new session; the context window (up to 12 messages) when a session is resumed.
    recent_messages: tuple[StoredMessage, ...]
