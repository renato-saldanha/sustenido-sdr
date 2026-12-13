"""The fixed texts and the cues of the agent (F05 spec §5, Textos fixos and Gatilhos)."""

from __future__ import annotations

import re
from datetime import date, time

import pytest

from sustenido_sdr.agent import texts
from sustenido_sdr.clock import FixedClock
from sustenido_sdr.config import parse_reference_date
from sustenido_sdr.facts import Fact
from sustenido_sdr.guardrails import HANDOFF_MESSAGE, Guardrails
from sustenido_sdr.store_info.status import store_status

CLOSED_INSTANT = "2026-11-07T14:00"  # Saturday afternoon: the next opening is 09/11/2026 09:00
FORMAL_ADDRESS = ("prezado", "prezada", "senhor", "senhora")
MARKDOWN = re.compile(r"\*\*|__|`|\[[^\]]*\]\([^)]*\)|^#|^\s*[-*] ", re.MULTILINE)
# The blocks of the Unicode emoji ranges plus the dingbats and the miscellaneous symbols.
EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")


def closed_status():
    return store_status(FixedClock(parse_reference_date(CLOSED_INSTANT)).now())


def rendered_texts() -> dict[str, tuple[str, tuple[Fact, ...], tuple[str, ...]]]:
    """Each fixed text as the agent renders it: (text, facts, extra values) that approve it."""
    status = closed_status()
    return {
        "instability": (texts.INSTABILITY_MESSAGE, (), ()),
        "introduction": (texts.INTRODUCTION_TEXT, (), ()),
        "introduction_with_question": (
            f"{texts.INTRODUCTION_TEXT} {texts.INTRODUCTION_QUESTION}",
            (),
            (),
        ),
        "identity": (texts.IDENTITY_TEXT, (), ()),
        "empathy_and_handoff": (f"{texts.EMPATHY_TEXT} {HANDOFF_MESSAGE}", (), ()),
        "handler_error": (texts.HANDLER_ERROR_TEXT, (), ()),
        "no_information": (texts.NO_INFORMATION_TEXT, (), ()),
        "ask_order_id": (texts.ASK_ORDER_ID_TEXT, (), ()),
        "order_not_found": (texts.ORDER_NOT_FOUND_TEXT.format(order_id=99), (), ("pedido 99",)),
        "ask_phone": (texts.ASK_PHONE_TEXT, (), ()),
        "verification_expired": (texts.VERIFICATION_EXPIRED_TEXT, (), ()),
        "wrong_phone_2": (f"{texts.WRONG_PHONE_TEXT} {texts.attempts_left_text(2)}", (), ()),
        "wrong_phone_1": (f"{texts.WRONG_PHONE_TEXT} {texts.attempts_left_text(1)}", (), ()),
        "more_options_7": (texts.more_options_text(7), (), ()),
        "more_options_1": (texts.more_options_text(1), (), ()),
        "blocked": (f"{texts.BLOCKED_TEXT} {HANDOFF_MESSAGE}", (), ()),
        "closed_store": (
            texts.CLOSED_STORE_TEXT.format(next_opening=status.next_opening_text),
            status.facts,
            (),
        ),
        "closing_question": (texts.CLOSING_QUESTION, (), ()),
        "deferred_intents": (texts.DEFERRED_INTENTS_TEXT, (), ()),
    }


@pytest.mark.parametrize("name", sorted(rendered_texts()))
def test_fixed_texts_pass_the_validator(guardrails: Guardrails, name: str) -> None:
    text, facts, extras = rendered_texts()[name]

    result = guardrails.validate(text, facts=facts, extra_values=extras)

    assert result.violations == (), name


@pytest.mark.parametrize("name", sorted(rendered_texts()))
def test_fixed_texts_have_no_formal_address_markdown_or_extra_emoji(name: str) -> None:
    text, _, _ = rendered_texts()[name]

    assert not any(word in text.lower() for word in FORMAL_ADDRESS), name
    assert MARKDOWN.search(text) is None, name
    assert len(EMOJI.findall(text)) <= 1, name


@pytest.mark.parametrize("name", sorted(rendered_texts()))
def test_fixed_texts_never_say_the_case_was_registered(name: str) -> None:
    """Regra 16: the agent registers and forwards nothing, so it never says it did."""
    text, _, _ = rendered_texts()[name]

    lowered = text.lower()
    assert not any(word in lowered for word in ("protocolo", "registr", "encaminhei"))


def test_instability_message_is_the_literal_of_the_prd() -> None:
    assert texts.INSTABILITY_MESSAGE == (
        "Estou com uma instabilidade aqui no momento. Tenta de novo em instantes ou chama a "
        "equipe no WhatsApp (67) 3321-4500."
    )


@pytest.mark.parametrize("with_question", [False, True])
def test_introduction_limits_and_topics(with_question: bool) -> None:
    text = texts.INTRODUCTION_TEXT
    if with_question:
        text = f"{text} {texts.INTRODUCTION_QUESTION}"

    assert len(text) <= texts.INTRODUCTION_MAX_CHARS
    lowered = text.lower()
    for topic in ("preço", "disponibilidade", "pedido", "regras da loja"):
        assert topic in lowered
    assert "Morgana" in text
    assert "assistente virtual" in text


def test_introduction_does_not_announce_out_of_scope_handling() -> None:
    # Owner's decision (10-11-2026): out-of-scope is handled when it happens, not announced.
    lowered = texts.INTRODUCTION_TEXT.lower()

    assert "outro assunto" not in lowered
    assert "jeitinho" not in lowered


def test_introduction_with_the_question_is_the_prd_text() -> None:
    assert f"{texts.INTRODUCTION_TEXT} {texts.INTRODUCTION_QUESTION}" == (
        "Oi! Eu sou a Morgana, assistente virtual da Empório da Música. Posso te ajudar a "
        "consultar preço e disponibilidade de instrumentos, status de pedido e as regras da "
        "loja (trocas, horários, pagamento). Como posso ajudar?"
    )


def test_identity_text_says_virtual_assistant() -> None:
    assert "assistente virtual" in texts.IDENTITY_TEXT
    assert texts.IDENTITY_TEXT.startswith("Eu sou a Morgana, a assistente virtual da Empório")


def test_attempts_left_text_agrees_in_number() -> None:
    assert texts.attempts_left_text(1) == "Você ainda tem 1 tentativa."
    assert texts.attempts_left_text(2) == "Você ainda tem 2 tentativas."


def test_more_options_text_agrees_in_number() -> None:
    """PRD §6 F06: a list of 5 ends with how many more there are and an offer to filter."""
    assert texts.more_options_text(7) == (
        "Tenho mais 7 opções. Quer que eu filtre por tipo ou faixa de preço?"
    )
    assert texts.more_options_text(1) == (
        "Tenho mais 1 opção. Quer que eu filtre por tipo ou faixa de preço?"
    )


def test_closed_store_text_carries_the_next_opening_and_the_holiday_caveat() -> None:
    status = closed_status()

    text = texts.CLOSED_STORE_TEXT.format(next_opening=status.next_opening_text)

    assert text == (
        "Agora a loja está fechada, e a equipe volta segunda-feira, 09/11/2026, às 09:00 "
        "(se não for feriado)."
    )
    assert status.next_opening is not None
    assert status.next_opening.date() == date(2026, 11, 9)
    assert status.next_opening.time() == time(9, 0)


@pytest.mark.parametrize(
    "message",
    [
        "Estou muito chateado, meu pedido atrasou",
        "to insatisfeito com a compra",
        "quero fazer uma reclamação",
        "fiquei decepcionado",
        "isso é um absurdo",
        "o atendimento foi péssimo",
        "o violão chegou quebrado",
        "meu pedido não chegou",
        "veio com defeito",
        "estou com muita raiva",
    ],
)
def test_complaint_cue_fires_on_the_closed_list(message: str) -> None:
    assert texts.is_complaint(message)


@pytest.mark.parametrize(
    "message",
    [
        "quero falar com um atendente",
        "qual o horário de sábado?",
        "quanto custa o Takamine GD20?",
        "meu pedido chegou ontem, obrigado",
        "bom dia",
    ],
)
def test_complaint_cue_stays_quiet_outside_the_list(message: str) -> None:
    assert not texts.is_complaint(message)


@pytest.mark.parametrize(
    "message",
    [
        "você é um robô?",
        "Você é uma pessoa de verdade?",
        "isso é um bot?",
        "estou falando com um chatbot",
        "você é humana?",
        "você é uma ia?",
        "é uma inteligência artificial?",
        "tem uma pessoa real aí?",
    ],
)
def test_identity_cue_fires_on_the_closed_list(message: str) -> None:
    assert texts.is_identity_question(message)


@pytest.mark.parametrize(
    "message",
    [
        "oi",
        "quanto custa o Takamine GD20?",
        "tem o bote salva-vidas?",
        "qual a sua cor favorita?",
    ],
)
def test_identity_cue_stays_quiet_outside_the_list(message: str) -> None:
    assert not texts.is_identity_question(message)
