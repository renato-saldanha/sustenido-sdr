"""Support of the CLI chat tests (F13): the in-process runner and the scripted standard input.

The chat runs as the contract describes (CLI Prerequisites, Configuration): the function of the
subcommand, with the arguments parsed by the executable's own parser, the standard input swapped
for the lines of the test and the outputs captured. The agent is the real one of F05 over a copy
of `data/` (`tests/unit/agent/conftest.py`), with scripted chat doubles; only the factory that
builds it is swapped, which is the seam the subcommand offers.
"""

from __future__ import annotations

import io
import re
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from sustenido_sdr.agent import Agent
from sustenido_sdr.cli import build_parser, chat
from sustenido_sdr.config import Settings
from sustenido_sdr.session import SessionState
from sustenido_sdr.tracing import TracerFactory
from tests.unit.agent.conftest import Harness

INTRODUCTION_START = "Oi! Eu sou a Morgana, assistente virtual da Empório da Música."
FAREWELL = "Até mais! 🎶"
CHAT_ROUTE = {"intents": ["chat"], "confidence": 0.95}
SESSION_LINE_PATTERN = r"^Sessão: (?P<id>\S+) \(use --session (?P=id) para retomar\)$"


@dataclass(frozen=True)
class ChatResult:
    code: int
    stdout: str
    stderr: str


def session_lines(stdout: str) -> list[re.Match[str]]:
    """The `Sessão: <id> (use --session <id> para retomar)` lines of the output, as matches."""
    matches = (re.match(SESSION_LINE_PATTERN, line) for line in stdout.splitlines())
    return [match for match in matches if match]


def stored_texts(chat: ChatRunner, session_id: str) -> list[str]:
    """The text of each message recorded in the history of the session, oldest first."""
    return [message["text"] for message in chat.harness.messages(session_id)["messages"]]


def sessions_on_disk(chat: ChatRunner) -> list[str]:
    """The IDs of the sessions that have a messages file in the history directory."""
    return sorted(
        name.removeprefix("sessions/").removesuffix(".json")
        for name in chat.harness.files()
        if not name.endswith(".state.json")
    )


class ScriptedStdin:
    """The standard input that `input()` reads: the scripted lines, then the end of the input.

    `before_read` maps the index of a read to a function called just before that line is handed out
    (to look at a file between two turns); `interrupt_at` makes that read raise `KeyboardInterrupt`,
    which is the Ctrl+C at the prompt.
    """

    def __init__(
        self,
        lines: Sequence[str] = (),
        *,
        before_read: Mapping[int, Callable[[], None]] | None = None,
        interrupt_at: int | None = None,
    ) -> None:
        self._lines = list(lines)
        self._before_read = dict(before_read or {})
        self._interrupt_at = interrupt_at
        self.reads = 0

    def readline(self) -> str:
        index = self.reads
        self.reads += 1
        if index in self._before_read:
            self._before_read[index]()
        if index == self._interrupt_at:
            raise KeyboardInterrupt
        return f"{self._lines[index]}\n" if index < len(self._lines) else ""

    def isatty(self) -> bool:
        return False


GD20_QUESTION = "quanto custa o Takamine GD20?"
GD20_SENTENCE = "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00."


def seed_session(harness: Harness) -> str:
    """The session S of the contract: introduced, with one turn about the GD20 already recorded."""
    sessions = harness.components.sessions
    session_id = sessions.create_session()
    sessions.append_turn(session_id, GD20_QUESTION, GD20_SENTENCE)
    sessions.save_state(session_id, SessionState(introduced=True))
    return session_id


def attach_callbacks(agent: object, callbacks: Sequence[object]) -> object:
    """Put the callbacks of the tracer on the chat doubles of the agent, as `start_agent` puts them
    on the real models (F16): the router's and the writer's, and nobody else's."""
    components = getattr(agent, "_c", None)
    if components is not None and callbacks:
        for model in (components.router.chat_model, components.writer.chat_model):
            model.callbacks = list(callbacks)
    return agent


class InterruptedAgent:
    """An agent whose answer is the Ctrl+C of the customer, who is waiting for it."""

    def __init__(self, agent: Agent) -> None:
        self._agent = agent

    def open_session(self):  # noqa: ANN201 - mirrors Agent
        return self._agent.open_session()

    def resume_session(self, session_id: str):  # noqa: ANN201 - mirrors Agent
        return self._agent.resume_session(session_id)

    def reply(self, session_id: str, message: str):  # noqa: ANN201 - mirrors Agent
        raise KeyboardInterrupt


class ChatRunner:
    """Runs `sustenido-sdr chat` in the process over the agent of a harness."""

    def __init__(
        self,
        harness: Harness,
        data_dir: Path,
        monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        self.harness = harness
        self._data_dir = data_dir
        self._monkeypatch = monkeypatch
        self._capsys = capsys
        # Outside the history folder, which some tests require to stay empty (Regra 15).
        self.log_file = harness.history_dir.parent / "logs" / "chat.log"

    def run(
        self,
        *argv: str,
        lines: Sequence[str] = (),
        stdin: ScriptedStdin | io.StringIO | None = None,
        agent: object | None = None,
        factory: Callable[[Settings, Sequence[object]], object] | None = None,
        tracer_factory: TracerFactory | None = None,
        **env: str,
    ) -> ChatResult:
        """Run the chat with the lines as the standard input (or `stdin`); `env` adds variables.

        The agent is the harness one unless `agent` (or a whole `factory`, called with the settings
        and the callbacks) says otherwise. `tracer_factory` is the test tracer of F16, if any; the
        callbacks of its tracer reach the chat doubles of the agent.
        """
        chosen = agent if agent is not None else self.harness.agent
        return self._run(
            argv,
            lines,
            stdin,
            factory or (lambda settings, callbacks: attach_callbacks(chosen, callbacks)),
            env,
            tracer_factory,
        )

    def run_real(
        self,
        *argv: str,
        lines: Sequence[str] = ("/sair",),
        **env: str,
    ) -> ChatResult:
        """Run the chat with the real start of the agent (`start_agent`), which runs the checks."""
        return self._run(argv, lines, None, None, env)

    def _run(
        self,
        argv: Sequence[str],
        lines: Sequence[str],
        stdin: ScriptedStdin | io.StringIO | None,
        factory: Callable[[Settings, Sequence[object]], object] | None,
        env: Mapping[str, str],
        tracer_factory: TracerFactory | None = None,
    ) -> ChatResult:
        defaults = {
            "LLM_MODE": "fake",
            "DATA_DIR": str(self._data_dir),
            "HISTORY_DIR": str(self.harness.history_dir),
            "CHAT_LOG_FILE": str(self.log_file),
        }
        for name, value in {**defaults, **env}.items():
            self._monkeypatch.setenv(name, value)
        self._monkeypatch.setattr(sys, "stdin", stdin or ScriptedStdin(lines))
        args = build_parser().parse_args(["chat", *argv])
        if factory is None:
            code = chat.run(args, tracer_factory=tracer_factory)
        else:
            code = chat.run(args, agent_factory=factory, tracer_factory=tracer_factory)
        captured = self._capsys.readouterr()
        return ChatResult(code, captured.out, captured.err)
