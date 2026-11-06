"""Fixtures of the agent tests (F05): the real components over a copy of `data/`, loaded once.

No LLM, no key and no network: the embeddings are the F01 double, the chat models are scripted
doubles that record every request, and nothing waits for real (the suite already runs close to its
60 s budget). The router and the writer are the real classes over those chat doubles, so what the
tests prove about the model is what reaches it.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from langchain_core.embeddings import DeterministicFakeEmbedding

from sustenido_sdr import startup
from sustenido_sdr.agent import AgentReply
from sustenido_sdr.agent.calls import ModelCallPolicy
from sustenido_sdr.agent.pipeline import Agent, AgentComponents
from sustenido_sdr.agent.writer import MorganaWriter
from sustenido_sdr.catalog.index import build_product_index
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.clock import FixedClock
from sustenido_sdr.config import parse_reference_date
from sustenido_sdr.data.store import DataStore, get_data_store, load_data_store
from sustenido_sdr.guardrails import Guardrails
from sustenido_sdr.orders import OrderLookup
from sustenido_sdr.policies import (
    PolicyIndex,
    PolicyManual,
    build_policy_index,
    parse_policy_manual,
)
from sustenido_sdr.providers import FakeChatModel
from sustenido_sdr.router import IntentRouter
from sustenido_sdr.session import OrderAttemptStore, SessionLocks, SessionStore
from sustenido_sdr.store_info import StoreInfo
from tests.conftest import DATA_DIR
from tests.unit.agent.doubles import FakeTime, HangingChatModel
from tests.unit.session.conftest import read_raw

# Saturday 10:00: the store is open, and the date is the one of the PRD examples.
DEFAULT_INSTANT = "2026-11-07T10:00"
EMBEDDING_SIZE = 64
POLICY_MIN_SIMILARITY = 0.69
F01_CHECK_COUNT = 5
# Fictitious phones cited by the PRD (Regra 29): the owner of order 8 and a number nobody has.
OWNER_PHONE = "(67) 99654-7821"
OWNER_PHONE_MARKER = "99654"
UNREGISTERED_PHONE = "(67) 99789-0124"


@pytest.fixture(scope="session")
def data_dir_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`, made once per session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("agent-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def store(data_dir_copy: Path) -> DataStore:
    """The real data, loaded once per session from the copy (read-only)."""
    return load_data_store(data_dir_copy)


@pytest.fixture(scope="session")
def guardrails(store: DataStore) -> Guardrails:
    return Guardrails(store)


@pytest.fixture(scope="session")
def catalog(store: DataStore) -> CatalogService:
    """The F06 service with the product index on the F01 embeddings double."""
    embeddings = DeterministicFakeEmbedding(size=EMBEDDING_SIZE)
    return CatalogService(store, build_product_index(store.products(), embeddings))


@pytest.fixture(scope="session")
def manual(policy_pages: tuple[str, ...]) -> PolicyManual:
    return parse_policy_manual(policy_pages)


@pytest.fixture(scope="session")
def policy_index(manual: PolicyManual) -> PolicyIndex:
    embeddings = DeterministicFakeEmbedding(size=EMBEDDING_SIZE)
    return build_policy_index(manual, embeddings, min_similarity=POLICY_MIN_SIMILARITY)


@dataclass
class Harness:
    """The default agent and everything a test needs to script it and to look at its effects."""

    agent: Agent
    components: AgentComponents
    router_model: FakeChatModel
    writer_model: FakeChatModel
    history_dir: Path
    clock: FixedClock
    time: FakeTime
    catalog: CatalogService
    store: DataStore

    # -- scripting --------------------------------------------------------------------------

    def route(self, intents: list[str], confidence: float = 0.9, **fields: object) -> None:
        """Queue the next JSON output of the router model."""
        output = {"intents": intents, "confidence": confidence, **fields}
        self.router_model.responses.append(json.dumps(output))

    def draft(self, *drafts: str) -> None:
        """Queue the next drafts of the writer model."""
        self.writer_model.responses.extend(drafts)

    # -- sessions ---------------------------------------------------------------------------

    def open(self) -> str:
        return self.agent.open_session().session_id

    def introduced(self) -> str:
        """The session S of the contract: "oi" already answered, under the same clock."""
        session_id = self.open()
        self.route(["chat"], 0.95)
        self.agent.reply(session_id, "oi")
        return session_id

    def ask(
        self,
        session_id: str,
        message: str,
        intents: list[str] | None = None,
        *,
        draft: str | tuple[str, ...] = (),
        confidence: float = 0.9,
        **fields: object,
    ) -> AgentReply:
        """Script the router (when intents are given) and the writer, then answer the message."""
        if intents is not None:
            self.route(intents, confidence, **fields)
        self.draft(*([draft] if isinstance(draft, str) else draft))
        return self.agent.reply(session_id, message)

    # -- looking ----------------------------------------------------------------------------

    def messages(self, session_id: str) -> dict:
        return read_raw(self.history_dir / "sessions" / f"{session_id}.json")

    def state(self, session_id: str) -> dict:
        return read_raw(self.history_dir / "sessions" / f"{session_id}.state.json")

    def writer_requests(self) -> list[dict]:
        """The data message (JSON) of each request the writer model received."""
        return [json.loads(request[1].content) for request in self.writer_model.requests]

    def files(self) -> list[str]:
        return sorted(
            path.relative_to(self.history_dir).as_posix()
            for path in self.history_dir.rglob("*")
            if path.is_file()
        )

    def all_requests_text(self) -> str:
        """Everything the router and the writer models received, as one text."""
        requests = [*self.router_model.requests, *self.writer_model.requests]
        return "\n".join(str(message.content) for request in requests for message in request)

    def with_components(self, **changes: object) -> Agent:
        """A new agent over the same disk with some component swapped for a double."""
        return Agent(replace(self.components, **changes))


HarnessFactory = Callable[..., Harness]


@pytest.fixture
def make_harness(
    tmp_path: Path,
    store: DataStore,
    catalog: CatalogService,
    manual: PolicyManual,
    policy_index: PolicyIndex,
    guardrails: Guardrails,
) -> HarnessFactory:
    def build(instant: str = DEFAULT_INSTANT) -> Harness:
        history_dir = tmp_path / "history"
        history_dir.mkdir(exist_ok=True)
        clock = FixedClock(parse_reference_date(instant))
        fake_time = FakeTime()
        router_model = FakeChatModel()
        writer_model = FakeChatModel()
        sessions = SessionStore(history_dir, clock)
        components = AgentComponents(
            router=IntentRouter(router_model),
            writer=MorganaWriter(writer_model),
            catalog=catalog,
            store_info=StoreInfo(manual, policy_index, clock),
            orders=OrderLookup(store, sessions, OrderAttemptStore(history_dir, clock), clock),
            guardrails=guardrails,
            sessions=sessions,
            locks=SessionLocks(),
            clock=clock,
            calls=ModelCallPolicy(monotonic=fake_time.monotonic, sleep=fake_time.sleep),
        )
        return Harness(
            agent=Agent(components),
            components=components,
            router_model=router_model,
            writer_model=writer_model,
            history_dir=history_dir,
            clock=clock,
            time=fake_time,
            catalog=catalog,
            store=store,
        )

    return build


@pytest.fixture
def harness(make_harness: HarnessFactory) -> Harness:
    """The default agent of the contract: Saturday 10:00, store open."""
    return make_harness()


@pytest.fixture
def hanging_model() -> Iterator[HangingChatModel]:
    """A chat model that never answers; released at the end so its threads can finish."""
    model = HangingChatModel()
    yield model
    model.release.set()


@pytest.fixture
def isolated_startup(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Only the F01 checks are registered and the process store has no cache."""
    monkeypatch.setattr(startup, "_REGISTRY", list(startup._REGISTRY[:F01_CHECK_COUNT]))
    get_data_store.cache_clear()
    yield
    get_data_store.cache_clear()
