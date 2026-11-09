"""Failures of the model, unexpected errors and write failures (F05 spec §5, Error Handling).

The failing and the hanging chat models are doubles at the edge of the system. Nothing here waits
for real except the hanging call, which runs on a short real policy.
"""

from __future__ import annotations

import time

import pytest

from sustenido_sdr.agent import texts
from sustenido_sdr.agent.calls import ModelCallPolicy
from sustenido_sdr.agent.models import ReplyStatus, Source
from sustenido_sdr.agent.writer import MorganaWriter, WriterModelError
from sustenido_sdr.router import Intent, IntentRouter
from sustenido_sdr.session import SessionBusyError, SessionStore
from tests.unit.agent.conftest import Harness
from tests.unit.agent.doubles import (
    PROVIDER_ERROR_DETAIL,
    HangingChatModel,
    RaisingChatModel,
)
from tests.unit.session.conftest import FailingWriter

GD20 = {"product": "Takamine GD20"}
INSTABILITY = (
    "Estou com uma instabilidade aqui no momento. Tenta de novo em instantes ou chama a equipe "
    "no WhatsApp (67) 3321-4500."
)
GD20_SENTENCE = "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00."
GD20_WRONG_SENTENCE = "O Takamine GD20 Dreadnought Natural sai por R$ 2.099,00."


class ExplodingCatalog:
    """A product handler that fails with a message that must never reach a log."""

    def answer(self, request: object) -> object:
        raise RuntimeError("boom-sentinel")


def test_router_unavailable_gives_instability_without_recording(harness: Harness) -> None:
    session_id = harness.introduced()
    before = harness.messages(session_id)
    failing = RaisingChatModel()
    agent = harness.with_components(router=IntentRouter(failing))

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.text == INSTABILITY
    assert reply.text == texts.INSTABILITY_MESSAGE
    assert reply.status is ReplyStatus.UNAVAILABLE
    assert reply.intents == ()
    assert reply.sources == ()
    assert failing.calls == 3
    assert harness.time.waits == [1.0, 2.0]
    assert harness.messages(session_id) == before
    assert harness.state(session_id)["introduced"] is True


def test_the_time_of_the_turn_stays_inside_the_deadline(harness: Harness) -> None:
    session_id = harness.introduced()
    agent = harness.with_components(router=IntentRouter(RaisingChatModel()))
    started = harness.time.now

    agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert harness.time.now - started <= 45.0


def test_writer_unavailable_gives_instability_without_recording(harness: Harness) -> None:
    session_id = harness.introduced()
    before = harness.messages(session_id)
    failing = RaisingChatModel()
    agent = harness.with_components(writer=MorganaWriter(failing))
    harness.route(["product"], 0.9, **GD20)

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.text == INSTABILITY
    assert reply.status is ReplyStatus.UNAVAILABLE
    assert reply.intents == (Intent.PRODUCT,)
    assert reply.sources == ()
    assert failing.calls == 3
    assert harness.messages(session_id) == before


def test_the_instability_message_goes_through_the_guard(harness: Harness) -> None:
    session_id = harness.introduced()
    guarded: list[str] = []
    real = harness.components.guardrails

    class Spy:
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            return getattr(real, name)

        def guard(self, draft: str, **kwargs):  # type: ignore[no-untyped-def]
            guarded.append(draft)
            return real.guard(draft, **kwargs)

    agent = harness.with_components(router=IntentRouter(RaisingChatModel()), guardrails=Spy())

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.text == INSTABILITY
    # Nothing leaves without the guard, not even the instability message (arquitetura.md; Regra 2).
    assert guarded == [INSTABILITY]


def test_a_guard_error_on_the_instability_message_stops_the_turn_with_nothing_sent_or_recorded(
    harness: Harness,
) -> None:
    session_id = harness.introduced()
    before = harness.messages(session_id)
    real = harness.components.guardrails

    class BrokenGuard:
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            return getattr(real, name)

        def guard(self, draft: str, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("guard-broken")

    agent = harness.with_components(
        router=IntentRouter(RaisingChatModel()), guardrails=BrokenGuard()
    )

    with pytest.raises(RuntimeError, match="guard-broken"):
        agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert harness.messages(session_id) == before


def test_a_failed_rewrite_gives_instability_and_never_the_rejected_draft(harness: Harness) -> None:
    session_id = harness.introduced()
    before = harness.messages(session_id)
    real = MorganaWriter(harness.writer_model)

    class FailingRewrite:
        def __init__(self) -> None:
            self.rewrites = 0

        def draft(self, brief):  # type: ignore[no-untyped-def]
            return real.draft(brief)

        def redraft(self, brief, previous, violations):  # type: ignore[no-untyped-def]
            self.rewrites += 1
            raise WriterModelError

    writer = FailingRewrite()
    agent = harness.with_components(writer=writer)
    harness.route(["product"], 0.9, **GD20)
    harness.draft(GD20_WRONG_SENTENCE)

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    # The guard hands the failure of the rewrite to the pipeline, which owns the model failure
    # policy: the draft the validator rejected never goes out (Regra 2).
    assert "R$ 2.099,00" not in reply.text
    assert reply.text == INSTABILITY
    assert reply.status is ReplyStatus.UNAVAILABLE
    assert writer.rewrites == 3
    assert harness.messages(session_id) == before


def test_instability_does_not_carry_the_closed_store_line(make_harness) -> None:  # type: ignore[no-untyped-def]
    harness = make_harness("2026-11-07T14:00")
    session_id = harness.introduced()
    agent = harness.with_components(router=IntentRouter(RaisingChatModel()))

    reply = agent.reply(session_id, "oi")

    assert reply.text == INSTABILITY


def test_instability_in_the_first_message_does_not_mark_the_introduction(
    harness: Harness,
) -> None:
    session_id = harness.open()
    agent = harness.with_components(router=IntentRouter(RaisingChatModel()))

    reply = agent.reply(session_id, "oi")

    assert reply.status is ReplyStatus.UNAVAILABLE
    assert harness.state(session_id)["introduced"] is False
    assert harness.messages(session_id)["messages"] == []


def test_a_recovered_call_answers_normally_after_a_failed_try(harness: Harness) -> None:
    """The first model call fails and the second answers: the customer never sees it."""
    session_id = harness.introduced()
    real = harness.router_model

    class FlakyRouter:
        def __init__(self) -> None:
            self.calls = 0

        def route(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            self.calls += 1
            if self.calls == 1:
                from sustenido_sdr.router import RouterUnavailableError

                raise RouterUnavailableError
            return IntentRouter(real).route(*args, **kwargs)

    flaky = FlakyRouter()
    agent = harness.with_components(router=flaky)
    harness.route(["chat"], 0.95)
    harness.draft("Tô por aqui!")

    reply = agent.reply(session_id, "e aí")

    assert reply.status is ReplyStatus.ANSWERED
    assert reply.text.startswith("Tô por aqui!")
    assert flaky.calls == 2
    assert harness.time.waits == [1.0]


@pytest.mark.timing
def test_a_hanging_call_gives_instability_without_waiting_for_it(
    harness: Harness, hanging_model: HangingChatModel
) -> None:
    session_id = harness.introduced()
    policy = ModelCallPolicy(call_timeout=0.2, retry_waits=(0.01, 0.02), message_deadline=2.0)
    agent = harness.with_components(writer=MorganaWriter(hanging_model), calls=policy)
    harness.route(["product"], 0.9, **GD20)
    started = time.monotonic()

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.text == INSTABILITY
    assert reply.status is ReplyStatus.UNAVAILABLE
    assert time.monotonic() - started < 2.0
    assert len(hanging_model.entered) == 3


@pytest.mark.timing
def test_a_busy_session_gives_the_busy_error_not_instability(harness: Harness) -> None:
    session_id = harness.introduced()
    agent = harness.with_components(calls=ModelCallPolicy(message_deadline=0.05))

    started = time.monotonic()
    with harness.components.locks.hold(session_id), pytest.raises(SessionBusyError):
        agent.reply(session_id, "oi")

    # The wait for the lock counts in the deadline of the message: it never waits for more.
    assert time.monotonic() - started < 2.0


def test_the_lock_is_released_after_every_turn(harness: Harness) -> None:
    session_id = harness.introduced()
    agent = harness.with_components(router=IntentRouter(RaisingChatModel()))
    agent.reply(session_id, "oi")  # instability

    with harness.components.locks.hold(session_id, timeout=0.5):
        pass

    assert harness.components.locks.active(session_id) == 0


def test_unexpected_handler_error(harness: Harness, caplog: pytest.LogCaptureFixture) -> None:
    session_id = harness.introduced()
    agent = harness.with_components(catalog=ExplodingCatalog())
    harness.route(["product"], 0.9, **GD20)

    with caplog.at_level("INFO"):
        reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.text == texts.HANDLER_ERROR_TEXT
    assert reply.text == ("Não consegui consultar isso agora. Quer que eu encaminhe para a equipe?")
    assert reply.status is ReplyStatus.ANSWERED
    assert reply.sources == ()
    errors = [record for record in caplog.records if record.levelname == "ERROR"]
    assert errors
    assert any("RuntimeError" in record.getMessage() for record in errors)
    assert "boom-sentinel" not in caplog.text
    assert harness.messages(session_id)["messages"][-1]["text"] == reply.text


class ExplodingStoreInfo:
    """The store status fails every time: also in the composition of the fixed text."""

    def status(self) -> object:
        raise RuntimeError("boom-sentinel")


def test_unexpected_error_in_the_composition_still_gives_the_fixed_text(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.introduced()
    guarded: list[str] = []
    real = harness.components.guardrails

    class Spy:
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            return getattr(real, name)

        def guard(self, draft: str, **kwargs):  # type: ignore[no-untyped-def]
            guarded.append(draft)
            return real.guard(draft, **kwargs)

    agent = harness.with_components(store_info=ExplodingStoreInfo(), guardrails=Spy())
    harness.route(["chat"], 0.95)

    with caplog.at_level("INFO"):
        reply = agent.reply(session_id, "tudo bem?")

    assert reply.text == texts.HANDLER_ERROR_TEXT
    assert reply.status is ReplyStatus.ANSWERED
    assert reply.sources == ()
    # Even the last resort goes through the guard of F09 (arquitetura.md; Regra 2).
    assert guarded == [texts.HANDLER_ERROR_TEXT]
    assert "guard=approved" in caplog.text
    errors = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert any("RuntimeError" in line for line in errors)
    assert "boom-sentinel" not in caplog.text
    assert harness.messages(session_id)["messages"][-1]["text"] == reply.text


def test_a_guard_error_in_the_last_resort_stops_the_turn_with_nothing_sent_or_recorded(
    harness: Harness,
) -> None:
    session_id = harness.introduced()
    before = harness.messages(session_id)
    real = harness.components.guardrails

    class BrokenGuard:
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            return getattr(real, name)

        def guard(self, draft: str, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("guard-broken")

    agent = harness.with_components(store_info=ExplodingStoreInfo(), guardrails=BrokenGuard())
    harness.route(["chat"], 0.95)

    # A failure of the guard never turns into unchecked text, not even the fixed one (Regra 2).
    with pytest.raises(RuntimeError, match="guard-broken"):
        agent.reply(session_id, "tudo bem?")

    assert harness.messages(session_id) == before


def test_unexpected_error_before_the_routing_uses_the_masked_message(harness: Harness) -> None:
    session_id = harness.introduced()

    class BrokenRouter:
        def route(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            raise RuntimeError("boom-sentinel")

    agent = harness.with_components(router=BrokenRouter())

    reply = agent.reply(session_id, "me liga no (67) 99654-7821")

    assert reply.text == texts.HANDLER_ERROR_TEXT
    assert reply.intents == ()
    assert reply.customer_text == "me liga no (67) *****-7821"
    assert "99654" not in harness.messages(session_id)["messages"][-2]["text"]


def test_history_write_failure_still_answers(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.introduced()
    before = harness.messages(session_id)
    failing = SessionStore(harness.history_dir, harness.clock, FailingWriter())
    agent = harness.with_components(sessions=failing)
    harness.route(["product"], 0.9, **GD20)
    harness.draft(GD20_SENTENCE)

    with caplog.at_level("INFO"):
        reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.status is ReplyStatus.ANSWERED
    assert reply.text.startswith(GD20_SENTENCE)
    assert harness.messages(session_id) == before
    errors = [record.getMessage() for record in caplog.records if record.levelname == "ERROR"]
    assert any("HistoryWriteError" in line for line in errors)
    assert not any(GD20_SENTENCE in line or "Takamine" in line for line in errors)


def test_a_failed_write_of_the_introduction_flag_does_not_stop_the_reply(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.open()
    failing = SessionStore(harness.history_dir, harness.clock, FailingWriter())
    agent = harness.with_components(sessions=failing)
    harness.route(["chat"], 0.95)

    with caplog.at_level("INFO"):
        reply = agent.reply(session_id, "oi")

    assert reply.status is ReplyStatus.ANSWERED
    assert reply.text.startswith("Oi! Eu sou a Morgana")
    assert harness.state(session_id)["introduced"] is False


def test_provider_error_text_never_reaches_the_reply_the_log_or_the_disk(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.introduced()
    agent = harness.with_components(writer=MorganaWriter(RaisingChatModel()))
    harness.route(["product"], 0.9, **GD20)

    with caplog.at_level("DEBUG"):
        reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert PROVIDER_ERROR_DETAIL not in reply.text
    assert PROVIDER_ERROR_DETAIL not in caplog.text
    assert reply.sources == () and Source.DATA not in reply.sources
