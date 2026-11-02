"""Deterministic reading of the masked message (F06 spec §6, Leitura da mensagem).

Closed lists of terms over the text normalized by F02's `normalize_name` (lowercase, no accents,
hyphens glued, other punctuation as one space). There is no model call, no negation ("não quero
de nylon" still reads nylon) and no number words: a misreading gives a less useful answer, never a
wrong value, because every value comes from the exact query of F02.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from sustenido_sdr.data.search import normalize_name

QUANTITY_MAX_DIGITS = 3
# 1 to 3 digits not glued to another digit, then "unidade(s)", with or without a space.
_QUANTITY = re.compile(rf"(?<![0-9])([0-9]{{1,{QUANTITY_MAX_DIGITS}}}) ?unidades?\b")
_PROMOTION_PREFIX = "promo"
_PROMOTION_TERMS = frozenset({"desconto", "descontos", "oferta", "ofertas"})
# Greetings come out first: "bom dia" is not a request for a recommendation.
_GREETINGS = re.compile(r"\b(?:bom dia|boa tarde|boa noite|tudo bom)\b")
_RECOMMENDATION_TERMS = frozenset(
    {
        "bom",
        "boa",
        "bons",
        "boas",
        "melhor",
        "melhores",
        "indica",
        "indicar",
        "indique",
        "indicacao",
        "recomenda",
        "recomendar",
        "recomende",
        "recomendacao",
        "sugere",
        "sugerir",
        "sugira",
        "sugestao",
        "ideal",
    }
)
# Raw `strings` values of the CSV.
STRING_TYPE_TERMS: Mapping[str, str] = MappingProxyType(
    {"nylon": "nylon", "nailon": "nylon", "aco": "steel"}
)
_ELECTRONICS_TERMS = frozenset(
    {
        "eletrico",
        "eletrica",
        "eletricos",
        "eletricas",
        "eletroacustico",
        "eletroacustica",
        "eletroacusticos",
        "eletroacusticas",
    }
)


@dataclass(frozen=True)
class MessageCues:
    """What the message says beyond the router entities."""

    quantity: int | None
    mentions_promotion: bool
    asks_recommendation: bool
    # Raw `strings` values asked for: `nylon`, `steel`.
    string_types: frozenset[str]
    wants_electronics: bool

    @property
    def has_type_qualifier(self) -> bool:
        return bool(self.string_types) or self.wants_electronics


def _quantity(text: str) -> int | None:
    found = _QUANTITY.search(text)
    if found is None:
        return None
    quantity = int(found.group(1))
    return quantity if quantity >= 1 else None


def read_cues(message: str, category: str | None = None) -> MessageCues:
    """Quantity, promotion and recommendation from the message; type qualifiers from the
    message and the category entity (the listing suggests refining by nylon, steel or
    electro-acoustic, so the next answer must apply it)."""
    text = normalize_name(message)
    terms = text.split()
    without_greetings = _GREETINGS.sub(" ", text).split()
    qualifier_terms = [*terms, *normalize_name(category or "").split()]
    return MessageCues(
        quantity=_quantity(text),
        mentions_promotion=any(
            term.startswith(_PROMOTION_PREFIX) or term in _PROMOTION_TERMS for term in terms
        ),
        asks_recommendation=any(term in _RECOMMENDATION_TERMS for term in without_greetings),
        string_types=frozenset(
            STRING_TYPE_TERMS[term] for term in qualifier_terms if term in STRING_TYPE_TERMS
        ),
        wants_electronics=any(term in _ELECTRONICS_TERMS for term in qualifier_terms),
    )
