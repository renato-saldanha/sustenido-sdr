"""Fixed texts and scope replies (F09 spec §5, §6)."""

from __future__ import annotations

from decimal import Decimal

from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.guardrails import texts

# --- fixed texts ---


def test_fixed_texts_match_the_prd() -> None:
    # Literal texts of the PRD (§6 F05 and F09); the safe text without facts has a capital first
    # letter (F09 spec, Suposição 5).
    assert texts.HANDOFF_MESSAGE == (
        "A nossa equipe te atende no WhatsApp (67) 3321-4500, com retorno em até 24 horas úteis."
    )
    assert texts.PRIVACY_SAFE_TEXT == (
        "Não consigo compartilhar esse dado por aqui, mas posso te ajudar com outra coisa."
    )
    assert texts.NO_FACTS_SAFE_TEXT == (
        "Não consegui confirmar essa informação, quer que eu encaminhe para a equipe?"
    )
    assert texts.STORE_WHATSAPP == "(67) 3321-4500"
    assert texts.STORE_CALL_PHONE == "(67) 3341-4444"
    assert texts.STORE_EMAIL == "contato@emporiodamusica.com.br"
    assert texts.TEAM_RESPONSE_TIME == "24 horas úteis"


def test_facts_render_as_label_and_canonical_form() -> None:
    facts = (
        Fact(kind=FactKind.PRICE, value=Decimal("2199.00"), label="preço", source="x:1"),
        Fact(kind=FactKind.POLICY, value="Prazo de 7 dias.", label="troca", source="x:2"),
    )
    assert texts.render_facts(facts) == "preço: R$ 2.199,00; troca: Prazo de 7 dias"
    assert texts.render_facts(()) == ""
