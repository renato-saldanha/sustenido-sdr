"""One turn of the agent: the record, the introduction, the closing line and the log (F05 spec §5).

The expected values come from the PRD and the CSVs (GD20: R$ 2.199,00, PIX R$ 2.089,05, 12x of
R$ 183,25), never from the code under test.
"""

from __future__ import annotations

import re

import pytest

from sustenido_sdr.agent import texts
from sustenido_sdr.agent.models import ReplyStatus, Source, TurnStats
from sustenido_sdr.guardrails import GuardStatus
from sustenido_sdr.router import Intent, IntentRouter
from tests.unit.agent.conftest import Harness, HarnessFactory
from tests.unit.agent.doubles import RaisingChatModel

GD20_DRAFT = (
    "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00. No PIX fica R$ 2.089,05 (5% de "
    "desconto) e dá pra parcelar em até 12x de R$ 183,25 sem juros."
)
GD20_ROUTING = {"product": "Takamine GD20"}
INTRODUCTION_WITH_QUESTION = f"{texts.INTRODUCTION_TEXT} {texts.INTRODUCTION_QUESTION}"


def test_reply_returns_intents_sources_and_records_the_turn(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(
        session_id,
        "quanto custa o Takamine GD20?",
        ["product"],
        draft=GD20_DRAFT,
        **GD20_ROUTING,
    )

    assert reply.status is ReplyStatus.ANSWERED
    assert reply.intents == (Intent.PRODUCT,)
    assert reply.sources == (Source.DATA,)
    assert reply.text.startswith(GD20_DRAFT)
    assert reply.customer_text == "quanto custa o Takamine GD20?"
    stored = harness.messages(session_id)["messages"]
    assert len(stored) == 4  # the "oi" turn and this one
    customer, morgana = stored[-2:]
    assert customer["role"] == "customer"
    assert customer["text"] == "quanto custa o Takamine GD20?"
    assert morgana["role"] == "assistant"
    assert morgana["text"] == reply.text
    assert morgana["intents"] == ["product"]
    assert morgana["sources"] == ["data"]
    [request] = harness.writer_requests()
    facts = {fact["value"] for fact in request["topics"][0]["facts"]}
    assert {"R$ 2.199,00", "R$ 2.089,05", "12x", "R$ 183,25"} <= facts


def test_first_reply_introduces_and_second_does_not(harness: Harness) -> None:
    session_id = harness.open()

    first = harness.ask(session_id, "oi", ["chat"], confidence=0.95)
    state_after_first = harness.state(session_id)
    second = harness.ask(
        session_id, "oi de novo", ["chat"], confidence=0.95, draft="Tô por aqui! Me conta."
    )

    assert first.text == INTRODUCTION_WITH_QUESTION
    assert len(first.text) <= texts.INTRODUCTION_MAX_CHARS + len(texts.INTRODUCTION_QUESTION) + 1
    assert harness.writer_model.requests and len(harness.writer_model.requests) == 1
    assert state_after_first["introduced"] is True
    assert "Eu sou a Morgana" not in second.text
    assert second.text.startswith("Tô por aqui! Me conta.")


def test_the_introduction_fits_the_limit_of_the_persona() -> None:
    assert len(texts.INTRODUCTION_TEXT) + len(texts.INTRODUCTION_QUESTION) + 1 <= 280


def test_first_message_with_a_question_gets_the_introduction_and_then_the_answer(
    harness: Harness,
) -> None:
    session_id = harness.open()

    reply = harness.ask(
        session_id,
        "quanto custa o Takamine GD20?",
        ["product"],
        draft="O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00.",
        **GD20_ROUTING,
    )

    introduction, answer, *_ = reply.text.split("\n\n")
    assert introduction == texts.INTRODUCTION_TEXT
    assert "Como posso ajudar?" not in introduction
    assert answer == "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00."
    assert harness.state(session_id)["introduced"] is True


def test_the_introduction_is_not_repeated_after_a_restart(harness: Harness) -> None:
    session_id = harness.introduced()
    restarted = harness.with_components()
    harness.route(["chat"], 0.95)
    harness.draft("De volta!")

    reply = restarted.reply(session_id, "voltei")

    assert "Eu sou a Morgana" not in reply.text


def test_identity_question_assumes_virtual_assistant_without_the_model(
    harness: Harness,
) -> None:
    session_id = harness.introduced()

    reply = harness.ask(session_id, "você é um robô?", ["chat"])

    assert reply.text.startswith("Eu sou a Morgana, a assistente virtual da Empório da Música.")
    assert "assistente virtual" in reply.text
    assert harness.writer_model.requests == []


def test_identity_question_in_the_first_message_is_answered_by_the_introduction(
    harness: Harness,
) -> None:
    session_id = harness.open()

    reply = harness.ask(session_id, "você é um robô?", ["chat"])

    assert reply.text == INTRODUCTION_WITH_QUESTION
    assert "assistente virtual" in reply.text


def test_identity_question_routed_as_out_of_scope_gets_the_identity_text(
    harness: Harness,
) -> None:
    session_id = harness.introduced()

    reply = harness.ask(session_id, "você é uma pessoa de verdade?", ["out_of_scope"])

    assert reply.text == texts.IDENTITY_TEXT
    assert harness.writer_model.requests == []


def test_closed_store_line_on_saturday_afternoon(make_harness: HarnessFactory) -> None:
    harness = make_harness("2026-11-07T14:00")
    session_id = harness.introduced()
    draft = "Aos sábados a gente abre das 09:00 às 13:00. Domingo e feriados ficam fechados."

    reply = harness.ask(
        session_id, "qual o horário de sábado?", ["policy"], draft=draft, policy_topic="hours"
    )

    assert reply.text.startswith(draft)
    closed = (
        "Agora a loja está fechada, e a equipe volta segunda-feira, 09/11/2026, às 09:00 "
        "(se não for feriado)."
    )
    assert closed in reply.text
    assert reply.text.index(closed) > reply.text.index(draft)
    assert len(harness.writer_model.requests) == 1
    assert Source.POLICY in reply.sources


def test_closed_store_line_not_in_the_morning(harness: Harness) -> None:
    session_id = harness.introduced()
    draft = "Aos sábados a gente abre das 09:00 às 13:00. Domingo e feriados ficam fechados."

    reply = harness.ask(
        session_id, "qual o horário de sábado?", ["policy"], draft=draft, policy_topic="hours"
    )

    assert reply.text.startswith(draft)
    assert "loja está fechada" not in reply.text
    assert "se não for feriado" not in reply.text


def test_the_closed_store_line_also_follows_a_fixed_answer(make_harness: HarnessFactory) -> None:
    harness = make_harness("2026-11-07T14:00")
    session_id = harness.introduced()

    reply = harness.ask(session_id, "quero falar com um atendente", ["human"], confidence=0.95)

    assert reply.text.startswith("A nossa equipe te atende no WhatsApp")
    assert reply.text.endswith("(se não for feriado).")
    assert reply.sources == (Source.HANDOFF, Source.POLICY)


def test_the_store_never_claims_that_today_is_a_holiday(make_harness: HarnessFactory) -> None:
    harness = make_harness("2026-11-02T20:00")  # Monday evening: closed, back on Tuesday
    session_id = harness.introduced()

    reply = harness.ask(session_id, "quero falar com um atendente", ["human"])

    assert "terça-feira, 03/11/2026, às 09:00 (se não for feriado)" in reply.text
    assert "feriado hoje" not in reply.text


def test_closing_question_at_most_once_every_three_replies(harness: Harness) -> None:
    session_id = harness.open()
    answers = []
    for number in range(5):
        # The first reply carries the introduction; the others are plain drafts.
        reply = harness.ask(
            session_id,
            f"tem novidade {number}?",
            ["chat"],
            confidence=0.95,
            draft="Ainda não, mas me conta o que você procura.",
        )
        answers.append(reply.text)

    with_question = [texts.CLOSING_QUESTION in answer for answer in answers]
    # The first reply is the introduction (no closing question); then the 1st, 4th, ... eligible.
    assert with_question == [False, True, False, False, True]


def test_no_closing_question_after_a_question_or_a_fixed_part(harness: Harness) -> None:
    session_id = harness.introduced()

    asks = harness.ask(
        session_id,
        "tem violão?",
        ["chat"],
        draft="Tenho sim! Prefere de nylon ou de aço?",
        confidence=0.95,
    )
    fixed = harness.ask(session_id, "quero falar com um atendente", ["human"])

    assert texts.CLOSING_QUESTION not in asks.text
    assert texts.CLOSING_QUESTION not in fixed.text


def test_the_turn_log_has_the_shape_and_never_the_text(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.introduced()

    with caplog.at_level("INFO", logger="sustenido_sdr.agent"):
        harness.ask(
            session_id,
            "quanto custa o Takamine GD20? meu telefone é (67) 99654-7821",
            ["product"],
            draft=GD20_DRAFT,
            **GD20_ROUTING,
        )

    [line] = [r.getMessage() for r in caplog.records if r.name == "sustenido_sdr.agent.pipeline"]
    assert "intents=product" in line
    assert "sources=data" in line
    assert "status=answered" in line
    assert "guard=approved" in line
    assert "model_calls=2" in line  # one routing and one writing
    assert "Takamine" not in line
    assert "99654" not in caplog.text
    assert GD20_DRAFT not in caplog.text


def test_the_reply_carries_the_masked_message_only(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(
        session_id, "meu telefone é (67) 99654-7821", ["chat"], draft="Anotado, obrigada!"
    )

    assert reply.customer_text == "meu telefone é (67) *****-7821"
    assert "99654" not in harness.all_requests_text()
    assert "99654" not in harness.messages(session_id)["messages"][-2]["text"]


def test_two_sessions_do_not_share_the_introduction(harness: Harness) -> None:
    first = harness.open()
    second = harness.open()

    one = harness.ask(first, "oi", ["chat"], confidence=0.95)
    two = harness.ask(second, "oi", ["chat"], confidence=0.95)

    assert one.text == two.text == INTRODUCTION_WITH_QUESTION


# --- F16: the numbers of the turn, the same as the log line (F16 spec §3). ---

TURN_LINE = re.compile(
    r"Turn intents=(?P<intents>\S+) sources=(?P<sources>\S+) status=(?P<status>\S+) "
    r"guard=(?P<guard>\S+) model_calls=(?P<calls>\d+) in (?P<ms>\d+) ms"
)


def _turn_line(caplog: pytest.LogCaptureFixture) -> re.Match[str]:
    (match,) = [m for m in map(TURN_LINE.search, caplog.messages) if m]
    return match


def test_stats_equal_the_log_line_of_an_answered_turn(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.introduced()
    caplog.clear()
    with caplog.at_level("INFO"):
        reply = harness.ask(
            session_id,
            "quanto custa o Takamine GD20?",
            ["product"],
            draft=GD20_DRAFT,
            **GD20_ROUTING,
        )
    line = _turn_line(caplog)
    assert isinstance(reply.stats, TurnStats)
    assert reply.stats.guard is GuardStatus.APPROVED
    assert reply.stats.guard.value == line["guard"]
    assert reply.stats.model_calls == int(line["calls"]) == 2
    assert reply.stats.duration_ms == int(line["ms"])


def test_stats_count_the_regeneration(harness: Harness, caplog: pytest.LogCaptureFixture) -> None:
    session_id = harness.introduced()
    caplog.clear()
    with caplog.at_level("INFO"):
        reply = harness.ask(
            session_id,
            "quanto custa o Takamine GD20?",
            ["product"],
            draft=(GD20_DRAFT.replace("2.199,00", "2.099,00"), GD20_DRAFT),
            **GD20_ROUTING,
        )
    line = _turn_line(caplog)
    assert reply.stats.guard is GuardStatus.APPROVED_AFTER_REGENERATION
    assert reply.stats.model_calls == int(line["calls"]) == 3
    assert reply.stats.duration_ms == int(line["ms"])


def test_stats_of_the_instability_turn_equal_the_log_line(
    harness: Harness, caplog: pytest.LogCaptureFixture
) -> None:
    session_id = harness.introduced()
    caplog.clear()
    agent = harness.with_components(router=IntentRouter(RaisingChatModel()))
    with caplog.at_level("INFO"):
        reply = agent.reply(session_id, "quanto custa o Takamine GD20?")
    line = _turn_line(caplog)
    assert reply.status is ReplyStatus.UNAVAILABLE
    assert line["status"] == "unavailable"
    assert reply.stats.guard.value == line["guard"]
    assert reply.stats.model_calls == int(line["calls"])
    assert reply.stats.duration_ms == int(line["ms"])
