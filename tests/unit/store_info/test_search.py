"""A question without a topic, or with `other`, goes to the F03 search (F08 spec §3, §5).

Contract items SVC-RETRIEVAL-01, SVC-RETRIEVAL-02 and SVC-CAMPAIGNS-02.
"""

from __future__ import annotations

import logging
from decimal import Decimal

import pytest

from sustenido_sdr.facts import FactKind
from sustenido_sdr.policies import (
    EmbeddingUnavailableError,
    PolicyIndex,
    PolicyManual,
    PolicyPassage,
)
from sustenido_sdr.store_info import StoreInfo, StoreInfoTopic
from tests.unit.store_info.conftest import (
    KeywordEmbeddings,
    StubIndex,
    clock_at,
    facts_from,
    percents,
)


class FailingIndex:
    """An index whose search always raises the given error."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def search(
        self, query: str, *, k: int = 4, min_similarity: float | None = None
    ) -> list[PolicyPassage]:
        raise self.error


def test_saturday_hours_through_real_index(
    manual: PolicyManual, keyword_index: PolicyIndex, keyword_embeddings: KeywordEmbeddings
) -> None:
    service = StoreInfo(manual, keyword_index, clock_at())
    before = len(keyword_embeddings.queries)
    answer = service.answer("horário de sábado")
    assert keyword_embeddings.queries[before:] == ["horário de sábado"]
    hours = [fact for fact in facts_from(answer, "manual §2") if fact.kind is FactKind.POLICY]
    assert len(hours) == 1
    assert "Sábado: 09:00 às 13:00" in hours[0].canonical
    assert "Domingo e Feriados: Fechado" in hours[0].canonical
    assert facts_from(answer, "manual §7.1") == []
    assert not answer.no_information
    # Control: §7.1 also says "horário" and does come back from this search.
    assert "7.1" in [passage.section for passage in keyword_index.search("horário de sábado")]


def test_internal_sections_never_become_facts(manual: PolicyManual) -> None:
    index = StubIndex(manual, ["1", "7.1", "7.2", "7.3", "10"])
    answer = StoreInfo(manual, index, clock_at()).answer("como funciona o atendimento de vocês?")
    assert answer.facts == ()
    assert answer.no_information
    assert answer.offer_handoff
    assert index.queries == ["como funciona o atendimento de vocês?"]


def test_campaign_section_from_search_is_replaced(manual: PolicyManual) -> None:
    index = StubIndex(manual, ["6.1", "6.2"])
    answer = StoreInfo(manual, index, clock_at()).answer("black friday tem desconto?")
    assert any(
        "promoções periódicas" in fact.canonical for fact in facts_from(answer, "manual §6.1")
    )
    texts = [fact.canonical for fact in answer.facts]
    assert not any(
        "descontos de 15% a 30%" in text or "descontos de 10% a 25%" in text for text in texts
    )
    assert {found for text in texts for found in percents(text)} <= {"5%"}
    assert answer.see_active_promotions


def test_payment_section_from_search_is_replaced(manual: PolicyManual) -> None:
    index = StubIndex(manual, ["3"])
    answer = StoreInfo(manual, index, clock_at()).answer("como posso pagar?")
    assert [fact.label for fact in facts_from(answer, "manual §3")] == [
        "Forma de pagamento: PIX",
        "Forma de pagamento: Cartão de Débito",
        "Forma de pagamento: Cartão de Crédito",
        "Forma de pagamento: Boleto Bancário",
    ]
    assert not any("Parcela mínima de R$ 100,00" in fact.canonical for fact in answer.facts)


def test_sections_follow_search_order_without_repeats(manual: PolicyManual) -> None:
    index = StubIndex(manual, ["8.1", "4.1", "8.1"])
    answer = StoreInfo(manual, index, clock_at()).answer("e a garantia?", StoreInfoTopic.OTHER)
    assert answer.sections == ("8.1", "4.1")
    # §8.1: the chunk and the deadline; §4.1: the chunk, the online caveat and the deadline.
    assert [fact.source for fact in answer.facts] == ["manual §8.1"] * 2 + ["manual §4.1"] * 3


def test_search_errors_pass_through(manual: PolicyManual) -> None:
    error = EmbeddingUnavailableError("Embeddings provider unreachable or timed out")
    service = StoreInfo(manual, FailingIndex(error), clock_at())
    with pytest.raises(EmbeddingUnavailableError) as info:
        service.answer("qual é a política de vocês?")
    assert info.value is error


def test_answer_never_logs_the_question(
    manual: PolicyManual, caplog: pytest.LogCaptureFixture
) -> None:
    service = StoreInfo(manual, StubIndex(manual, ["2", "5.1"]), clock_at())
    with caplog.at_level(logging.DEBUG):
        service.answer("meu telefone é (67) 99789-0123, qual o horário?")
        service.answer(
            "quanto é o frete?",
            StoreInfoTopic.SHIPPING,
            order_total=Decimal("487.31"),
            destination="Dourados",
        )
    assert caplog.records
    assert "99789" not in caplog.text
    assert "telefone" not in caplog.text
    assert "Dourados" not in caplog.text
    assert "487" not in caplog.text
