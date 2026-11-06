"""Deterministic reading of the masked message: quantity, promotion, recommendation and type.

Oracle: the closed lists of the F06 spec (§6, Leitura da mensagem).
"""

from __future__ import annotations

import pytest

from sustenido_sdr.catalog.cues import read_cues


@pytest.mark.parametrize(
    ("message", "quantity"),
    [
        ("quero 3 unidades do Martin D-28", 3),
        ("1 unidade", 1),
        ("3unidades", 3),
        ("Quero 12 Unidades, pode ser?", 12),
    ],
)
def test_quantity_is_digits_followed_by_unit(message: str, quantity: int) -> None:
    assert read_cues(message).quantity == quantity


@pytest.mark.parametrize(
    "message",
    ["quero 3 do D-28", "Martin D-28", "0 unidades", "1234 unidades", "três unidades"],
)
def test_quantity_needs_the_unit_word(message: str) -> None:
    assert read_cues(message).quantity is None


@pytest.mark.parametrize(
    ("message", "mentions"),
    [
        ("Tem promoção?", True),
        ("promo", True),
        ("tem desconto?", True),
        ("alguma oferta?", True),
        ("tem preço promocional?", True),
        ("quanto custa?", False),
    ],
)
def test_promotion_mention_terms(message: str, mentions: bool) -> None:
    assert read_cues(message).mentions_promotion is mentions


@pytest.mark.parametrize(
    ("message", "asks"),
    [
        ("violão bom pra criança?", True),
        ("bom dia, quais violões até mil?", False),
        ("Boa tarde! tudo bom? quais ukuleles vocês têm?", False),
        ("qual o melhor?", True),
        ("me indica um teclado", True),
        ("qual a sugestão de vocês?", True),
    ],
)
def test_recommendation_cue_ignores_greetings(message: str, asks: bool) -> None:
    assert read_cues(message).asks_recommendation is asks


@pytest.mark.parametrize(
    ("message", "category", "string_types", "electronics"),
    [
        ("e de nylon?", "violão de nylon", {"nylon"}, False),
        ("tem de aço?", None, {"steel"}, False),
        ("quero um elétrico", None, set(), True),
        ("nylon ou aço?", None, {"nylon", "steel"}, False),
        ("e de nailon?", None, {"nylon"}, False),
        ("e esse?", "violões eletroacústicos", set(), True),
        ("quanto custa?", "violões", set(), False),
    ],
)
def test_type_qualifiers_from_category_and_message(
    message: str, category: str | None, string_types: set[str], electronics: bool
) -> None:
    cues = read_cues(message, category)
    assert cues.string_types == frozenset(string_types)
    assert cues.wants_electronics is electronics
    assert cues.has_type_qualifier is bool(string_types or electronics)
