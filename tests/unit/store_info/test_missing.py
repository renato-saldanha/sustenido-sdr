"""Subjects the manual does not cover (F08 spec §6): recognized by rule on the question."""

from __future__ import annotations

import pytest

from sustenido_sdr.store_info import UnknownSubject
from sustenido_sdr.store_info.content import unknown_subject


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
