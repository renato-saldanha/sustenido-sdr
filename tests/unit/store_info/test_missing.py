"""Subjects the manual does not cover and an empty search (F08 spec §5, §6).

Contract items SVC-MISSING-01 and SVC-MISSING-02.
"""

from __future__ import annotations

import pytest

from sustenido_sdr.store_info import StoreInfo, StoreInfoTopic, UnknownSubject
from sustenido_sdr.store_info.content import unknown_subject
from tests.unit.store_info.conftest import StubIndex


@pytest.mark.parametrize(
    ("question", "topic", "subject"),
    [
        ("vocês fazem retirada na loja?", StoreInfoTopic.SHIPPING, UnknownSubject.STORE_PICKUP),
        ("vocês entregam aos domingos?", StoreInfoTopic.SHIPPING, UnknownSubject.SUNDAY_DELIVERY),
        ("qual a voltagem do teclado?", None, UnknownSubject.VOLTAGE),
    ],
)
def test_pdf_examples_are_unknown_subjects(
    service: StoreInfo,
    stub_index: StubIndex,
    question: str,
    topic: StoreInfoTopic | None,
    subject: UnknownSubject,
) -> None:
    answer = service.answer(question, topic)
    assert answer.facts == ()
    assert answer.no_information
    assert answer.offer_handoff
    assert answer.unknown_subject is subject
    assert stub_index.queries == []


@pytest.mark.parametrize(
    ("question", "subject"),
    [
        ("posso retirar o violão na loja?", UnknownSubject.STORE_PICKUP),
        ("é bivolt?", UnknownSubject.VOLTAGE),
        ("220 v", UnknownSubject.VOLTAGE),
    ],
)
def test_unknown_subject_variants(question: str, subject: UnknownSubject) -> None:
    assert unknown_subject(question) is subject


def test_return_question_is_not_pickup() -> None:
    assert unknown_subject("o frete de devolução é por conta da loja?") is None


def test_empty_search_is_no_information(service: StoreInfo, stub_index: StubIndex) -> None:
    answer = service.answer("vocês têm estacionamento?")
    assert answer.facts == ()
    assert answer.no_information
    assert answer.offer_handoff
    assert answer.unknown_subject is None
    assert stub_index.queries == ["vocês têm estacionamento?"]
