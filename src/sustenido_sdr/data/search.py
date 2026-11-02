"""Name normalization and product search (F02 spec §6, Busca por nome).

Matching is by whole token, with adjacent tokens joined on both sides (`gd 20` = `gd20`,
`takaminegd20` = `takamine gd20`). There is no prefix match and no edit distance: `d28` must not
match `D-28E`, and a wrong product price is worse than "not found" (Regra 1).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from fractions import Fraction
from types import MappingProxyType

from sustenido_sdr.data.models import Product, ProductCandidate

MAX_JOINED_TERMS = 4
SEARCH_MAX_CANDIDATES = 5

# Closed list (F02 spec §3, Suposição 5). `e` stays out: it appears glued to models (`110e`).
STOPWORDS = frozenset(
    {
        "o",
        "a",
        "os",
        "as",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "no",
        "na",
        "nos",
        "nas",
        "em",
        "com",
        "pra",
        "para",
        "por",
    }
)

# Hyphens and apostrophes disappear without leaving a space (`D-28` -> `d28`, `'50s` -> `50s`).
_DASHES = f"{chr(0x2010)}-{chr(0x2015)}{chr(0x2212)}"  # U+2010..U+2015 and the minus sign
_GLUED_CHARACTERS = re.compile(f"[-{_DASHES}'{chr(0x2019)}]")
_NOT_ALPHANUMERIC = re.compile(r"[^0-9a-z]+")

# Normalized forms (F02 spec §6, Sinônimos de categoria). `cordas` is deliberately absent: it is
# an accessory and appears in product names ("7 Cordas").
CATEGORY_SYNONYMS: Mapping[str, tuple[int, ...]] = MappingProxyType(
    {
        **dict.fromkeys(("guitarra", "guitarras"), (1,)),
        **dict.fromkeys(("baixo", "baixos"), (2,)),
        **dict.fromkeys(("contrabaixo", "contrabaixos"), (2, 8)),
        **dict.fromkeys(("bateria", "baterias", "percussao"), (3,)),
        **dict.fromkeys(
            ("teclado", "teclados", "piano", "pianos", "sintetizador", "sintetizadores"), (4,)
        ),
        **dict.fromkeys(("violao", "violoes"), (5,)),
        **dict.fromkeys(("sopro", "sopros"), (6, 7)),
        **dict.fromkeys(
            (
                "flauta",
                "flautas",
                "clarinete",
                "clarinetes",
                "saxofone",
                "saxofones",
                "sax",
                "oboe",
                "oboes",
                "madeiras",
            ),
            (6,),
        ),
        **dict.fromkeys(
            (
                "trompete",
                "trompetes",
                "trombone",
                "trombones",
                "tuba",
                "tubas",
                "trompa",
                "trompas",
                "metais",
            ),
            (7,),
        ),
        **dict.fromkeys(
            (
                "violino",
                "violinos",
                "viola",
                "violas",
                "violoncelo",
                "violoncelos",
                "cello",
                "cellos",
            ),
            (8,),
        ),
        **dict.fromkeys(("ukulele", "ukuleles"), (9,)),
    }
)


def normalize_name(text: str) -> str:
    """Lowercase, no accents, hyphens and apostrophes glued, other punctuation as one space."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    without_marks = "".join(char for char in decomposed if not unicodedata.combining(char))
    glued = _GLUED_CHARACTERS.sub("", without_marks)
    return _NOT_ALPHANUMERIC.sub(" ", glued).strip()


def query_terms(text: str) -> tuple[str, ...]:
    """The normalized terms of a query, without the stop words."""
    return tuple(token for token in normalize_name(text).split() if token not in STOPWORDS)


def _joined_forms(tokens: Iterable[str]) -> frozenset[str]:
    """Every concatenation of 1 to `MAX_JOINED_TERMS` adjacent tokens."""
    listed = list(tokens)
    return frozenset(
        "".join(listed[start:stop])
        for start in range(len(listed))
        for stop in range(start + 1, min(start + MAX_JOINED_TERMS, len(listed)) + 1)
    )


def _term_matches(terms: tuple[str, ...], index: int, forms: frozenset[str]) -> bool:
    """True when some run of up to 4 adjacent terms that contains this one is a name form."""
    for start in range(max(0, index - MAX_JOINED_TERMS + 1), index + 1):
        for stop in range(index + 1, min(start + MAX_JOINED_TERMS, len(terms)) + 1):
            if "".join(terms[start:stop]) in forms:
                return True
    return False


def adherence(terms: tuple[str, ...], product: Product) -> Fraction:
    """Matched terms divided by the query terms; a category synonym matches its products."""
    forms = _joined_forms(normalize_name(product.name).split())
    matched = 0
    for index, term in enumerate(terms):
        by_category = product.category_id in CATEGORY_SYNONYMS.get(term, ())
        if by_category or _term_matches(terms, index, forms):
            matched += 1
    return Fraction(matched, len(terms))


def rank_products(query: str, products: Iterable[Product]) -> list[ProductCandidate]:
    """Every product with adherence above zero: adherence desc, price asc, id asc."""
    terms = query_terms(query)
    if not terms:
        return []
    candidates = []
    for product in products:
        score = adherence(terms, product)
        if score > 0:
            candidates.append(ProductCandidate(product, score))
    candidates.sort(key=lambda c: (-c.adherence, c.product.price, c.product.product_id))
    return candidates
