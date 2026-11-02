"""A sweep of every fact the F08 can return (contract item SVC-WORDING-01; spec §7).

The F09 validator allows every value of the canonical forms and of the labels, so no fact may say
"é feriado", call the manual internal, or carry a campaign percentage (Regras 2 e 6).
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from sustenido_sdr.facts import Fact
from sustenido_sdr.policies import PolicyManual
from sustenido_sdr.store_info import StoreInfo, StoreInfoTopic
from tests.unit.store_info.conftest import StubIndex, clock_at, percents

# Saturday after closing, and Wednesday inside the opening hours.
CLOCKS = ("2026-11-07T14:00", "2026-11-04T10:00")
QUESTION = "pode me explicar?"
FORBIDDEN = ("é feriado", "documento interno", "manual interno")


@pytest.fixture(scope="module")
def swept_facts(manual: PolicyManual) -> list[Fact]:
    facts: list[Fact] = []
    for instant in CLOCKS:
        service = StoreInfo(manual, StubIndex(manual), clock_at(instant))
        for topic in StoreInfoTopic:
            if topic is not StoreInfoTopic.OTHER:
                facts.extend(service.answer(QUESTION, topic).facts)
        facts.extend(
            service.answer(
                QUESTION,
                StoreInfoTopic.SHIPPING,
                order_total=Decimal("450.00"),
                destination="Campo Grande",
            ).facts
        )
        facts.extend(
            service.answer("Tem frete grátis para Dourados?", StoreInfoTopic.SHIPPING).facts
        )
        for chunk in manual.chunks:
            searched = StoreInfo(manual, StubIndex(manual, [chunk.section]), clock_at(instant))
            facts.extend(searched.answer(QUESTION).facts)
    return facts


def _texts(facts: list[Fact]) -> list[str]:
    return [text for fact in facts for text in (fact.canonical, fact.label)]


def test_no_fact_says_holiday_or_internal_document(
    swept_facts: list[Fact], manual: PolicyManual
) -> None:
    assert swept_facts
    lowered = [text.lower() for text in _texts(swept_facts)]
    for expression in FORBIDDEN:
        assert not any(expression in text for text in lowered), expression
    # Control: the manual does call itself an internal document (§10).
    assert "documento interno" in manual.chunk("10").text.lower()


def test_only_pix_percent_in_facts(swept_facts: list[Fact], manual: PolicyManual) -> None:
    found = {value for text in _texts(swept_facts) for value in percents(text)}
    assert found == {"5%"}
    # Control: the manual does carry campaign percentages (§6.1).
    assert "15% a 30%" in manual.chunk("6.1").text
