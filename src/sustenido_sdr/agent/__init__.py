"""The agent (PRD §6 F05): the Morgana pipeline that answers each customer message in process.

Nothing is read or written at import time. The session errors of F11 are re-exported because they
reach the caller of `Agent` unchanged (the CLI shows "Não encontrei essa conversa." for them).
"""

from sustenido_sdr.agent.assembly import start_agent
from sustenido_sdr.agent.models import AgentReply, ReplyStatus, SessionStart, Source, TurnStats
from sustenido_sdr.agent.pipeline import Agent, AgentComponents
from sustenido_sdr.agent.texts import INSTABILITY_MESSAGE
from sustenido_sdr.session import (
    HistoryWriteError,
    InvalidSessionIdError,
    SessionBusyError,
    SessionNotFoundError,
)

__all__ = [
    "INSTABILITY_MESSAGE",
    "Agent",
    "AgentComponents",
    "AgentReply",
    "HistoryWriteError",
    "InvalidSessionIdError",
    "ReplyStatus",
    "SessionBusyError",
    "SessionNotFoundError",
    "SessionStart",
    "Source",
    "TurnStats",
    "start_agent",
]
