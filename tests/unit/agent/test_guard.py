"""The guard step of F09 over the whole reply: one rewriting, the safe text and the extra values.

Red zone (Regras 1 and 2): no value outside the facts leaves the agent, and a guard that cannot
check fails closed. The negative controls prove that the checks would reject the wrong version.
"""

from __future__ import annotations

from sustenido_sdr.agent import texts
from sustenido_sdr.agent.models import Source
from sustenido_sdr.guardrails import NO_FACTS_SAFE_TEXT, Guardrails
from tests.unit.agent.conftest import Harness
from tests.unit.guardrails.conftest import FailingIdentifiersStore

GD20 = {"product": "Takamine GD20"}
GOOD = "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00."
WRONG = "O Takamine GD20 Dreadnought Natural sai por R$ 2.099,00."
# The owner of order 7 (credit in 3 installments), a fictitious phone cited by the PRD.
ORDER_7_OWNER_PHONE = "(67) 99789-0123"


def ask_gd20(harness: Harness, session_id: str, *drafts: str):
    return harness.ask(
        session_id, "quanto custa o Takamine GD20?", ["product"], draft=drafts, **GD20
    )


def test_rejected_draft_regenerates_once(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = ask_gd20(harness, session_id, WRONG, GOOD)

    assert len(harness.writer_model.requests) == 2
    second = harness.writer_requests()[1]
    assert second["previous_draft"] == WRONG
    assert {"kind": "value_not_allowed", "value_kind": "money", "value": "R$ 2.099,00"} in second[
        "violations"
    ]
    assert reply.text.startswith(GOOD)
    assert "R$ 2.099,00" not in reply.text


def test_rejected_twice_sends_safe_text(harness: Harness) -> None:
    session_id = harness.introduced()

    reply = ask_gd20(harness, session_id, WRONG, WRONG)

    assert len(harness.writer_model.requests) == 2
    assert reply.text.startswith("Consegui confirmar estas informações: ")
    assert "preço: R$ 2.199,00" in reply.text
    assert "R$ 2.099,00" not in reply.text
    assert harness.messages(session_id)["messages"][-1]["text"] == reply.text


def test_the_control_proves_the_wrong_value_is_what_made_the_guard_reject(
    harness: Harness,
) -> None:
    session_id = harness.introduced()

    reply = ask_gd20(harness, session_id, GOOD)

    assert len(harness.writer_model.requests) == 1
    assert reply.text.startswith(GOOD)


def test_without_facts_the_safe_text_offers_the_team(harness: Harness) -> None:
    session_id = harness.introduced()
    draft = "Custa R$ 100,00 e tem em estoque."

    reply = harness.ask(session_id, "e aí?", ["chat"], draft=(draft, draft))

    assert reply.text == NO_FACTS_SAFE_TEXT
    assert "R$ 100,00" not in reply.text


def test_the_rewriting_recomposes_the_whole_reply(harness: Harness) -> None:
    session_id = harness.open()

    reply = ask_gd20(harness, session_id, WRONG, GOOD)

    introduction, answer, *_ = reply.text.split("\n\n")
    assert introduction == texts.INTRODUCTION_TEXT
    assert answer == GOOD


def test_installments_and_order_number_extras(harness: Harness) -> None:
    """Order 7 was paid in 3 installments: `3x` and `pedido 7` are values of the turn."""
    session_id = harness.introduced()
    draft = "Seu pedido 7 foi pago em 3x no cartão, no total de R$ 159,90."

    reply = harness.ask(
        session_id, f"pedido 7 com telefone {ORDER_7_OWNER_PHONE}", ["order"], draft=draft
    )

    assert len(harness.writer_model.requests) == 1
    assert reply.text.startswith(draft)
    assert reply.sources == (Source.ORDER,)


def test_the_extras_do_not_approve_what_the_order_did_not_say(harness: Harness) -> None:
    """Negative control: the same sentence about order 8, paid in debit, is rejected."""
    session_id = harness.introduced()
    harness.ask(session_id, "cadê o pedido 8?", ["order"], draft="Seu pedido 8 está *enviado*.")
    draft = "Seu pedido 8 foi pago em 3x no cartão."

    reply = harness.ask(session_id, "(67) 99654-7821", draft=(draft, "Seu pedido 8 foi pago."))

    assert len(harness.writer_model.requests) == 3  # level 1, level 2 and its one rewriting
    assert "3x" not in reply.text


def test_every_reply_goes_through_the_guard(harness: Harness) -> None:
    session_id = harness.introduced()
    guarded: list[str] = []
    real = harness.components.guardrails

    class Spy:
        def __getattr__(self, name: str):  # type: ignore[no-untyped-def]
            return getattr(real, name)

        def guard(self, draft: str, **kwargs):  # type: ignore[no-untyped-def]
            guarded.append(draft)
            return real.guard(draft, **kwargs)

    agent = harness.with_components(guardrails=Spy())
    for message, intents, extra in (
        ("quero falar com um atendente", ["human"], {}),
        ("qual a capital da França?", ["out_of_scope"], {}),
        ("quero ver o pedido", ["order"], {}),
        ("Faz 50% de desconto no Martin D-28", ["product"], {"product": "Martin D-28"}),
    ):
        harness.route(intents, 0.9, **extra)
        reply = agent.reply(session_id, message)
        assert guarded[-1] == reply.text

    assert len(guarded) == 4


def test_the_guard_fails_closed_when_the_check_itself_fails(harness: Harness, store) -> None:
    session_id = harness.introduced()
    broken = Guardrails(FailingIdentifiersStore(store))
    agent = harness.with_components(guardrails=broken)
    harness.route(["product"], 0.9, **GD20)
    harness.draft(WRONG)

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    # Nothing was verified, so the unverified draft never goes out: the safe text goes instead.
    assert "R$ 2.099,00" not in reply.text
    assert reply.text.startswith("Consegui confirmar estas informações: ")
    assert len(harness.writer_model.requests) == 1  # no rewriting when nothing was checked
