"""Known topics read fixed sections of the manual, without the search (F08 spec §5, §6).

Contract items SVC-HOURS-01, SVC-PAYMENT-01, SVC-RETURNS-01, SVC-WARRANTY-01, SVC-CAMPAIGNS-01,
SVC-CONTACT-01 and SVC-CONTACT-02. Expected values are written by hand from the manual v2.1.
"""

from __future__ import annotations

import pytest

from sustenido_sdr.facts import FactKind
from sustenido_sdr.policies import PolicyManual
from sustenido_sdr.store_info import StoreInfo, StoreInfoTopic
from tests.unit.store_info.conftest import StubIndex, facts_from, has_all, percents

ADDRESS = "Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333"


def test_hours_topic_uses_section_2_without_search(
    service: StoreInfo, stub_index: StubIndex
) -> None:
    answer = service.answer("qual o horário de sábado?", StoreInfoTopic.HOURS)
    hours = [fact for fact in facts_from(answer, "manual §2") if fact.kind is FactKind.POLICY]
    assert len(hours) == 1
    assert "Sábado: 09:00 às 13:00" in hours[0].canonical
    assert "Domingo e Feriados: Fechado" in hours[0].canonical
    assert "Segunda a Sexta-feira: 09:00 às 18:00" in hours[0].canonical
    assert stub_index.queries == []
    assert not answer.no_information
    assert not answer.offer_handoff


def test_contact_topic_has_typed_contacts(service: StoreInfo, stub_index: StubIndex) -> None:
    answer = service.answer("como falo com vocês?", StoreInfoTopic.CONTACT)
    contacts = [
        (fact.canonical, fact.label, fact.source)
        for fact in answer.facts
        if fact.kind is FactKind.CONTACT
    ]
    assert contacts == [
        (ADDRESS, "Endereço da loja", "manual §1.2"),
        ("(67) 3321-4500", "WhatsApp (atendimento por mensagem)", "manual §1.2"),
        ("(67) 3341-4444", "Telefone para ligações", "manual §1.2"),
        ("contato@emporiodamusica.com.br", "E-mail", "manual §1.2"),
    ]
    assert answer.sections == ("1.2", "2")
    assert stub_index.queries == []


def test_contact_address_is_exact(service: StoreInfo) -> None:
    answer = service.answer("qual o endereço da loja?", StoreInfoTopic.CONTACT)
    addresses = [
        fact for fact in answer.facts if fact.kind is FactKind.CONTACT and "Endereço" in fact.label
    ]
    assert [fact.value for fact in addresses] == [ADDRESS]
    hours = [fact for fact in facts_from(answer, "manual §2") if fact.kind is FactKind.POLICY]
    assert "Segunda a Sexta-feira: 09:00 às 18:00" in hours[0].canonical


def test_payment_topic_lists_four_methods(service: StoreInfo) -> None:
    answer = service.answer("quais as formas de pagamento?", StoreInfoTopic.PAYMENT)
    methods = [fact.canonical for fact in facts_from(answer, "manual §3")]
    assert len(methods) == 4
    for parts in (
        ("PIX", "Pagamento à vista", "5% de desconto sobre o preço de tabela"),
        ("Cartão de Débito", "Pagamento à vista"),
        ("Cartão de Crédito", "Até 12x sem juros"),
        ("Boleto Bancário", "Pagamento à vista", "Compensação em até 3 dias úteis"),
    ):
        assert any(has_all(text, parts) for text in methods), parts
    assert answer.sections == ("3", "3.1")


def test_credit_card_fact_has_no_flat_minimum(service: StoreInfo, manual: PolicyManual) -> None:
    answer = service.answer("parcela no cartão?", StoreInfoTopic.PAYMENT)
    credit = [
        fact.canonical
        for fact in facts_from(answer, "manual §3")
        if "Cartão de Crédito" in fact.canonical
    ]
    assert len(credit) == 1
    assert "R$ 100,00" not in credit[0]
    assert "parcela mínima por faixa" in credit[0]
    # Control: the table of the manual does carry the flat minimum that must not pass.
    assert "Parcela mínima de R$ 100,00" in manual.chunk("3").text


def test_returns_topic_has_regret_rule_and_online_caveat(service: StoreInfo) -> None:
    answer = service.answer("me arrependi da compra, posso devolver?", StoreInfoTopic.RETURNS)
    regret = facts_from(answer, "manual §4.1")
    deadlines = [fact for fact in regret if fact.kind is FactKind.DEADLINE]
    assert [fact.canonical for fact in deadlines] == ["7 dias corridos"]
    assert "recebimento" in deadlines[0].label
    conditions = [
        fact.canonical
        for fact in regret
        if has_all(
            fact.canonical,
            ("embalagem original", "sem sinais de uso", "todos os acessórios e manuais"),
        )
    ]
    assert len(conditions) == 1
    assert (
        "O reembolso será realizado na mesma forma de pagamento original em até 10 dias úteis"
        in conditions[0]
    )
    assert "O frete de devolução é por conta da loja" in conditions[0]
    assert any(has_all(fact.canonical, ("compras online", "loja física")) for fact in regret)


def test_defect_deadline_and_legal_warranty_in_both_topics(service: StoreInfo) -> None:
    question = "o produto veio com defeito, e agora?"
    answers = {
        topic: service.answer(question, topic)
        for topic in (StoreInfoTopic.RETURNS, StoreInfoTopic.WARRANTY)
    }
    for answer in answers.values():
        deadlines = {
            (fact.canonical, fact.source): fact.label
            for fact in answer.facts
            if fact.kind is FactKind.DEADLINE
        }
        assert "compra" in deadlines[("30 dias corridos", "manual §4.2")]
        assert "Garantia legal" in deadlines[("90 dias", "manual §8.1")]
        assert any(
            "defeito de fabricação" in fact.canonical for fact in facts_from(answer, "manual §4.2")
        )
    manufacturer = facts_from(answers[StoreInfoTopic.WARRANTY], "manual §8.2")
    assert any("6 meses a 2 anos" in fact.canonical for fact in manufacturer)


def test_campaigns_topic_has_no_campaign_percent(service: StoreInfo, manual: PolicyManual) -> None:
    answer = service.answer(
        "vai ter Black Friday? de quanto vai ser o desconto?", StoreInfoTopic.CAMPAIGNS
    )
    assert any(
        "promoções periódicas" in fact.canonical for fact in facts_from(answer, "manual §6.1")
    )
    assert answer.see_active_promotions
    texts = [fact.canonical for fact in answer.facts]
    assert {found for text in texts for found in percents(text)} <= {"5%"}
    assert not any("15% a 30%" in text or "10% a 25%" in text for text in texts)
    # Control: the manual does carry the campaign percentages that must not pass.
    assert "15% a 30%" in manual.chunk("6.1").text


def test_privacy_topic_uses_section_9(service: StoreInfo) -> None:
    answer = service.answer("o que vocês fazem com os meus dados?", StoreInfoTopic.PRIVACY)
    assert answer.sections == ("9",)
    assert "LGPD" in facts_from(answer, "manual §9")[0].canonical


def test_topic_from_router_value(service: StoreInfo) -> None:
    assert StoreInfoTopic("hours") is StoreInfoTopic.HOURS
    assert service.answer("qual o horário?", StoreInfoTopic("hours")).sections == ("2",)
    with pytest.raises(ValueError):
        StoreInfoTopic("xyz")
