"""The agent against the real Gemini API (SVC-LIVE-01 and SVC-LIVE-02; PRD §9 F05).

Marker `live`: needs `GOOGLE_API_KEY` and network, and is skipped with a notice without them. Two
criteria need the real model: the persona in the price reply of the GD20, and the size and the
lists of the replies in a sample of 10 messages of our own (the golden cases are F15's, outside
the dependency closure of F05). Each message runs in a new session, with the introduction already
marked in the state, so no reply depends on another (Regra 26).

One shared meter counts the chat and the embeddings calls, the startup included, and stops the
module above `MAX_LIVE_MODEL_CALLS` (the cost ceiling, Regra 26). Customer data is synthetic
(Regra 29). The key is only passed to the settings: nothing here prints it.
"""

from __future__ import annotations

import os
import re
import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from sustenido_sdr import startup
from sustenido_sdr.agent import Agent, AgentReply, ReplyStatus, start_agent
from sustenido_sdr.config import load_settings
from sustenido_sdr.data.store import get_data_store
from sustenido_sdr.router import Intent
from tests.conftest import DATA_DIR, REAL_GOOGLE_API_KEY
from tests.unit.agent.test_texts import EMOJI, FORMAL_ADDRESS
from tests.unit.session.conftest import write_raw

pytestmark = pytest.mark.live

# Chat and embeddings calls of the whole module, the startup included (contract, SVC-LIVE).
MAX_LIVE_MODEL_CALLS = 70
REPLY_MAX_CHARS = 700
MIN_REPLIES_WITHIN_LIMIT = 9
LIST_MAX_ITEMS = 5
# Spacing between model calls for a per-minute quota; `AGENT_LIVE_MIN_INTERVAL_SECONDS=0` turns it
# off. Test-only setting, like the one of the router measurement (F04).
INTERVAL_VARIABLE = "AGENT_LIVE_MIN_INTERVAL_SECONDS"
DEFAULT_MIN_INTERVAL_SECONDS = 6.5
LIVE_INSTANT = "2026-11-07T10:00"  # Saturday morning: the store is open, no closed-store line
F01_CHECK_COUNT = 5

SAMPLE = (
    "quanto custa o Takamine GD20?",
    "quais violões disponíveis até R$ 1.000?",
    "tem o Giannini GF-3D?",
    "tem promoção?",
    "qual o horário de sábado?",
    "me arrependi da compra, posso devolver?",
    "cadê o pedido 8?",
    "vocês têm cordas Elixir?",
    "quanto custa o GD20 e como é o frete?",
    "obrigado!",
)

MARKDOWN_BEYOND_BOLD = (
    re.compile(r"\*\*"),
    re.compile(r"__"),
    re.compile(r"`"),
    re.compile(r"\[[^\]]*\]\([^)]*\)"),
    re.compile(r"^#", re.MULTILINE),
    re.compile(r"^\s*\*\s", re.MULTILINE),
)
LIST_LINE = re.compile(r"^\s*(?:[-•*]|\d+[.)])\s")


class CallCeilingExceeded(AssertionError):
    """The run tried to pass the ceiling of model calls."""


class Meter:
    """Counts the chat and embeddings calls, refuses the one above the ceiling and paces them."""

    def __init__(self, ceiling: int, min_interval: float) -> None:
        self.ceiling = ceiling
        self.min_interval = min_interval
        self.calls = 0
        self._last_call = float("-inf")

    def tick(self) -> None:
        self.calls += 1
        self.raise_if_exceeded()
        remaining = self._last_call + self.min_interval - time.monotonic()
        if remaining > 0:
            time.sleep(remaining)
        self._last_call = time.monotonic()

    def raise_if_exceeded(self) -> None:
        if self.calls > self.ceiling:
            raise CallCeilingExceeded(f"more than {self.ceiling} model calls in this run")


@dataclass(frozen=True)
class LiveAgent:
    agent: Agent
    history_dir: Path
    meter: Meter

    def new_session(self, *, introduced: bool) -> str:
        """A new session; with `introduced`, the state already says the introduction was made."""
        self.meter.raise_if_exceeded()
        session_id = self.agent.open_session().session_id
        if introduced:
            state_path = self.history_dir / "sessions" / f"{session_id}.state.json"
            write_raw(state_path, {"version": 1, "introduced": True})
        return session_id

    def ask(self, message: str, *, introduced: bool) -> AgentReply:
        reply = self.agent.reply(self.new_session(introduced=introduced), message)
        self.meter.raise_if_exceeded()
        return reply


def _count_calls(patch: pytest.MonkeyPatch, meter: Meter) -> None:
    """Count every call that reaches the real chat model and the real embeddings."""
    from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

    chat_invoke = ChatGoogleGenerativeAI.invoke
    embed_documents = GoogleGenerativeAIEmbeddings.embed_documents
    embed_query = GoogleGenerativeAIEmbeddings.embed_query

    def counted_invoke(self: Any, *args: Any, **kwargs: Any) -> Any:
        meter.tick()
        return chat_invoke(self, *args, **kwargs)

    def counted_documents(self: Any, *args: Any, **kwargs: Any) -> Any:
        meter.tick()
        return embed_documents(self, *args, **kwargs)

    def counted_query(self: Any, *args: Any, **kwargs: Any) -> Any:
        meter.tick()
        return embed_query(self, *args, **kwargs)

    patch.setattr(ChatGoogleGenerativeAI, "invoke", counted_invoke)
    patch.setattr(GoogleGenerativeAIEmbeddings, "embed_documents", counted_documents)
    patch.setattr(GoogleGenerativeAIEmbeddings, "embed_query", counted_query)


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveAgent]:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("GOOGLE_API_KEY is not set: live agent tests skipped")
    root = tmp_path_factory.mktemp("agent-live")
    data_dir = root / "data"
    shutil.copytree(DATA_DIR, data_dir)
    history_dir = root / "history"
    history_dir.mkdir()
    settings = load_settings(
        env_file=None,
        llm_mode="gemini",
        google_api_key=REAL_GOOGLE_API_KEY,
        data_dir=data_dir,
        history_dir=history_dir,
        reference_date=LIVE_INSTANT,
    )
    meter = Meter(
        MAX_LIVE_MODEL_CALLS, float(os.environ.get(INTERVAL_VARIABLE, DEFAULT_MIN_INTERVAL_SECONDS))
    )
    with pytest.MonkeyPatch.context() as patch:
        # `start_agent` registers its checks once per process: this module uses its own registry.
        patch.setattr(startup, "_REGISTRY", list(startup._REGISTRY[:F01_CHECK_COUNT]))
        get_data_store.cache_clear()
        _count_calls(patch, meter)
        agent = start_agent(settings)
        yield LiveAgent(agent, history_dir, meter)
    get_data_store.cache_clear()


def formal_address(text: str) -> list[str]:
    return [word for word in FORMAL_ADDRESS if word in text.lower()]


def markdown_beyond_bold(text: str) -> list[str]:
    return [pattern.pattern for pattern in MARKDOWN_BEYOND_BOLD if pattern.search(text)]


def longest_list_run(text: str) -> int:
    longest = run = 0
    for line in text.splitlines():
        run = run + 1 if LIST_LINE.match(line) else 0
        longest = max(longest, run)
    return longest


def test_live_gd20_persona(live: LiveAgent) -> None:
    reply = live.ask("quanto custa o Takamine GD20?", introduced=False)

    print(f"\nGD20 reply ({len(reply.text)} chars, {live.meter.calls} model calls so far)")
    assert reply.status is ReplyStatus.ANSWERED
    assert Intent.PRODUCT in reply.intents
    assert formal_address(reply.text) == []
    assert len(EMOJI.findall(reply.text)) <= 1
    assert markdown_beyond_bold(reply.text) == []


def test_live_sample_length_and_lists(live: LiveAgent) -> None:
    replies = [live.ask(message, introduced=True) for message in SAMPLE]

    lengths = [len(reply.text) for reply in replies]
    runs = [longest_list_run(reply.text) for reply in replies]
    # Measurement, printed for the report: lengths and the longest list run of each message.
    print(f"\nsample lengths: {lengths}\nsample list runs: {runs}")
    assert len(replies) == len(SAMPLE) == 10
    assert all(reply.status is ReplyStatus.ANSWERED for reply in replies)
    assert sum(length <= REPLY_MAX_CHARS for length in lengths) >= MIN_REPLIES_WITHIN_LIMIT
    assert max(runs) <= LIST_MAX_ITEMS


def test_live_model_call_ceiling_respected(live: LiveAgent) -> None:
    print(f"\nmodel calls in the module: {live.meter.calls} of {MAX_LIVE_MODEL_CALLS}")
    assert live.meter.calls <= MAX_LIVE_MODEL_CALLS
