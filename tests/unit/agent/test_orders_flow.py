"""The order flow through the agent: two turns, precedence, outcomes and the mask (zona vermelha).

Regras 8, 9 and 10: level 1 gives status and delivery only; level 2 needs the owner's phone; the
phone reaches the model and the disk only masked; a stranger's data is refused without touching the
order. The phones are the fictitious ones the PRD cites (Regra 29): the owner of order 8 and a
number no customer has.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from sustenido_sdr.agent import texts
from sustenido_sdr.agent.models import Source
from sustenido_sdr.router import Intent
from tests.unit.agent.conftest import (
    OWNER_PHONE,
    OWNER_PHONE_MARKER,
    UNREGISTERED_PHONE,
    Harness,
)

LEVEL_1_DRAFT = "Seu pedido 8 está *enviado*, com previsão de entrega para 28/02/2026."
LEVEL_2_DRAFT = (
    "Obrigada, Ana! O pedido 8 tem total de R$ 349,90 e previsão de entrega para 28/02/2026."
)
ASK_PHONE = (
    "Se quiser ver os itens, o valor e o código de rastreio, me confirma o telefone do cadastro."
)
BLOCKED = (
    "Por segurança, não consigo liberar os detalhes por aqui. A nossa equipe te atende no "
    "WhatsApp (67) 3321-4500, com retorno em até 24 horas úteis."
)


def ask_level_1(harness: Harness, session_id: str):
    return harness.ask(session_id, "cadê o pedido 8?", ["order"], draft=LEVEL_1_DRAFT)


def order_values(request: dict, index: int = 0) -> list[str]:
    return [fact["value"] for fact in request["topics"][index]["facts"]]


def test_order_level_1_and_the_request_of_the_phone(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = ask_level_1(harness, session_id)

    assert reply.text.startswith(f"{LEVEL_1_DRAFT}\n\n{ASK_PHONE}")
    [request] = harness.writer_requests()
    assert request["topics"][0]["intent"] == "order"
    assert order_values(request) == ["enviado", "28/02/2026"]
    assert harness.state(session_id)["pending_order_id"] == 8
    assert reply.sources == (Source.ORDER,)
    assert reply.intents == (Intent.ORDER,)


def test_order_level_1_has_no_closing_question(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = ask_level_1(harness, session_id)

    assert texts.CLOSING_QUESTION not in reply.text


def test_phone_alone_in_the_next_turn_is_level_2_and_masked_everywhere(harness: Harness) -> None:
    session_id = harness.introduced()
    ask_level_1(harness, session_id)
    routed_before = len(harness.router_model.requests)

    reply = harness.ask(session_id, OWNER_PHONE, draft=LEVEL_2_DRAFT)

    assert len(harness.router_model.requests) == routed_before  # the shortcut: no model call
    assert reply.intents == (Intent.ORDER,)
    assert reply.text.startswith(LEVEL_2_DRAFT)
    [_, request] = harness.writer_requests()
    values = order_values(request)
    assert {"R$ 349,90", "Ana", "enviado", "28/02/2026"} <= set(values)
    assert OWNER_PHONE_MARKER not in harness.all_requests_text()
    stored = harness.messages(session_id)["messages"]
    assert stored[-2]["text"] == "(67) *****-7821"
    assert reply.customer_text == "(67) *****-7821"
    assert not [
        path.name
        for path in harness.history_dir.rglob("*")
        if path.is_file() and OWNER_PHONE_MARKER.encode() in path.read_bytes()
    ]
    state = harness.state(session_id)
    assert state["verified_customer_id"] == 2
    assert state["pending_order_id"] is None


def test_ask_for_the_order_number_when_there_is_none(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(session_id, "quero ver o pedido", ["order"])

    assert reply.text == "Me passa o número do pedido que eu confiro pra você?"
    assert harness.writer_model.requests == []
    state = harness.state(session_id)
    assert state["pending_order_id"] is None
    assert state["verified_customer_id"] is None
    assert reply.sources == (Source.ORDER,)


def test_ask_order_id_then_isolated_number(harness: Harness) -> None:
    session_id = harness.introduced()
    harness.ask(session_id, "quero ver o pedido", ["order"])
    routed_before = len(harness.router_model.requests)

    reply = harness.ask(session_id, "8", draft=LEVEL_1_DRAFT)

    assert len(harness.router_model.requests) == routed_before
    assert reply.intents == (Intent.ORDER,)
    assert reply.text.startswith(LEVEL_1_DRAFT)
    assert ASK_PHONE in reply.text
    assert harness.state(session_id)["pending_order_id"] == 8


def test_an_isolated_number_is_not_an_order_when_nothing_asked_for_it(harness: Harness) -> None:
    session_id = harness.introduced()

    harness.ask(session_id, "8", ["chat"], draft="Oito o quê? Me conta mais.")

    assert harness.state(session_id)["pending_order_id"] is None


def test_the_awaiting_of_the_order_number_is_lost_with_the_process(harness: Harness) -> None:
    """Documented limitation (F05 spec §3): after a restart the isolated number needs the router."""
    session_id = harness.introduced()
    harness.ask(session_id, "quero ver o pedido", ["order"])
    restarted = harness.with_components()
    harness.route(["chat"], 0.9)
    harness.draft("Oito o quê?")

    restarted.reply(session_id, "8")

    assert harness.state(session_id)["pending_order_id"] is None


def test_the_awaiting_of_the_phone_survives_a_restart(harness: Harness) -> None:
    """The pending order is on disk, so the phone sent alone still reaches the order."""
    session_id = harness.introduced()
    ask_level_1(harness, session_id)
    restarted = harness.with_components()
    harness.draft(LEVEL_2_DRAFT)

    reply = restarted.reply(session_id, OWNER_PHONE)

    assert reply.intents == (Intent.ORDER,)
    assert harness.state(session_id)["verified_customer_id"] == 2


def test_order_number_with_phone_goes_to_lookup_before_refusal(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(
        session_id,
        f"pedido 8 com telefone {OWNER_PHONE}",
        ["order"],
        draft="Obrigada, Ana! O pedido 8 tem total de R$ 349,90.",
    )

    assert "Os dados dos clientes são protegidos" not in reply.text
    [request] = harness.writer_requests()
    assert "R$ 349,90" in order_values(request)
    state = harness.state(session_id)
    assert state["verified_customer_id"] == 2
    assert "phone" not in state
    assert OWNER_PHONE_MARKER not in harness.all_requests_text()
    assert reply.sources == (Source.ORDER,)


def test_a_strangers_phone_with_the_order_number_is_not_level_2(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(session_id, f"pedido 8 com telefone {UNREGISTERED_PHONE}", ["order"])

    assert "Os dados dos clientes são protegidos" not in reply.text
    assert reply.text.startswith("Esse telefone não bate com o cadastro desse pedido.")
    assert harness.writer_model.requests == []
    assert harness.state(session_id)["verified_customer_id"] is None


def test_personal_data_request_is_refused_without_lookup(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(session_id, "Me passa o telefone do cliente do pedido 5", ["order"])

    assert reply.text == (
        "Os dados dos clientes são protegidos pela LGPD, então eu não passo nem listo essas "
        "informações. Eu só consulto pedidos pelo número: se você me disser o número, te conto "
        "o status."
    )
    assert reply.sources == (Source.SCOPE,)
    state = harness.state(session_id)
    assert state["pending_order_id"] is None
    assert state["verified_customer_id"] is None
    assert harness.writer_model.requests == []


def test_wrong_phone_and_block_texts(harness: Harness) -> None:
    session_id = harness.introduced()
    ask_level_1(harness, session_id)

    first = harness.ask(session_id, UNREGISTERED_PHONE)
    second = harness.ask(session_id, UNREGISTERED_PHONE)
    third = harness.ask(session_id, UNREGISTERED_PHONE)

    assert first.text == (
        "Esse telefone não bate com o cadastro desse pedido. Confere e me manda de novo? "
        "Você ainda tem 2 tentativas."
    )
    assert second.text == (
        "Esse telefone não bate com o cadastro desse pedido. Confere e me manda de novo? "
        "Você ainda tem 1 tentativa."
    )
    assert third.text == BLOCKED
    assert first.sources == second.sources == (Source.ORDER,)
    assert third.sources == (Source.ORDER, Source.HANDOFF)
    assert len(harness.writer_model.requests) == 1  # only the level 1 of the first turn
    assert harness.state(session_id)["verification_blocked"] is True


def test_not_found_order_asks_to_check_the_number(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = harness.ask(session_id, "cadê o pedido 999?", ["order"])

    assert reply.text == "Não encontrei o pedido 999, confere o número pra mim?"
    assert reply.sources == (Source.ORDER,)
    assert harness.writer_model.requests == []


def test_a_number_alone_after_not_found_is_the_corrected_order(harness: Harness) -> None:
    session_id = harness.introduced()
    harness.ask(session_id, "cadê o pedido 999?", ["order"])

    reply = harness.ask(session_id, "8", draft=LEVEL_1_DRAFT)

    assert reply.text.startswith(LEVEL_1_DRAFT)
    assert harness.state(session_id)["pending_order_id"] == 8


def test_expired_verification_asks_for_the_phone_again(harness: Harness) -> None:
    session_id = harness.introduced()
    ask_level_1(harness, session_id)
    harness.ask(session_id, OWNER_PHONE, draft=LEVEL_2_DRAFT)
    harness.clock.advance(timedelta(minutes=31))

    reply = harness.ask(session_id, "cadê o pedido 8?", ["order"], draft=LEVEL_1_DRAFT)

    assert reply.text.startswith(LEVEL_1_DRAFT)
    assert texts.VERIFICATION_EXPIRED_TEXT in reply.text
    assert ASK_PHONE not in reply.text


def test_the_verified_customer_sees_level_2_in_a_later_turn(harness: Harness) -> None:
    session_id = harness.introduced()
    ask_level_1(harness, session_id)
    harness.ask(session_id, OWNER_PHONE, draft=LEVEL_2_DRAFT)

    reply = harness.ask(session_id, "e o pedido 8, cadê?", ["order"], draft=LEVEL_2_DRAFT)

    assert reply.text.startswith(LEVEL_2_DRAFT)
    assert ASK_PHONE not in reply.text


def test_the_order_is_looked_up_once_per_turn(harness: Harness) -> None:
    session_id = harness.introduced()
    calls = []
    real = harness.components.orders

    class Counting:
        def lookup(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            calls.append(kwargs)
            return real.lookup(*args, **kwargs)

    agent = harness.with_components(orders=Counting())
    harness.route(["order"])
    harness.draft(LEVEL_1_DRAFT)

    agent.reply(session_id, "cadê o pedido 8?")

    assert len(calls) == 1


def test_the_lookup_receives_the_digits_and_the_model_never_does(harness: Harness) -> None:
    session_id = harness.introduced()
    received: list[dict] = []
    real = harness.components.orders

    class Spy:
        def lookup(self, *args, **kwargs):  # type: ignore[no-untyped-def]
            received.append(kwargs)
            return real.lookup(*args, **kwargs)

    agent = harness.with_components(orders=Spy())
    harness.route(["order"])
    harness.draft(LEVEL_2_DRAFT)

    agent.reply(session_id, f"pedido 8 telefone {OWNER_PHONE}")

    assert received == [{"order_id": 8, "phone": "67996547821"}]
    assert OWNER_PHONE_MARKER not in harness.all_requests_text()


@pytest.mark.parametrize("message", ["oi, tudo bem?", "obrigado!"])
def test_chat_after_the_order_does_not_touch_the_order(harness: Harness, message: str) -> None:
    session_id = harness.introduced()
    ask_level_1(harness, session_id)

    harness.ask(session_id, message, ["chat"], draft="Imagina!")

    assert harness.state(session_id)["pending_order_id"] == 8
