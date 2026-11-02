"""Helpers of the catalog tests: fact lookup, the raw CSV oracle and embeddings doubles.

Expected values come from the raw CSVs (through `tests/unit/data/helpers.py`) or from the PRD
numbers, never from the code under test.
"""

from __future__ import annotations

import threading
from collections.abc import Iterable
from decimal import Decimal

from langchain_core.embeddings import Embeddings

from sustenido_sdr.catalog.index import build_product_index
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.store import DataStore
from sustenido_sdr.facts import Fact, FactKind
from tests.conftest import SENTINEL_KEY
from tests.unit.data.helpers import raw_row

# Words of the catalog texts: instrument types, string types, levels and uses.
VOCABULARY = (
    "violão",
    "ukulele",
    "guitarra",
    "contrabaixo",
    "bateria",
    "teclado",
    "piano",
    "nylon",
    "aço",
    "eletroacústico",
    "clássico",
    "folk",
    "dreadnought",
    "soprano",
    "concert",
    "tenor",
    "barítono",
    "iniciante",
    "estudante",
    "criança",
    "leve",
    "confortável",
    "palco",
    "estúdio",
    "choro",
)


def raw_product(product_id: int) -> dict[str, str]:
    """The product row of the versioned CSV, the independent oracle."""
    return raw_row("products", "product_id", product_id)


def raw_price(product_id: int) -> Decimal:
    """`price_brl` read as text, never through float (Regra 4)."""
    return Decimal(raw_product(product_id)["price_brl"])


def raw_available(product_id: int) -> bool:
    """`active` with stock above zero, read from the raw CSV (Regra 3)."""
    row = raw_product(product_id)
    return row["status"] == "active" and int(row["stock_quantity"]) > 0


def labels(facts: Iterable[Fact]) -> list[str]:
    return [fact.label for fact in facts]


def by_label(facts: Iterable[Fact]) -> dict[str, Fact]:
    """The facts of one item by label (a label appears once per item)."""
    found: dict[str, Fact] = {}
    for fact in facts:
        assert fact.label not in found, f"label repeated in one item: {fact.label}"
        found[fact.label] = fact
    return found


def canonical(facts: Iterable[Fact]) -> dict[str, str]:
    """Label -> canonical form (`R$ 2.199,00`, `12x`, `5%` or the text)."""
    return {label: fact.canonical for label, fact in by_label(facts).items()}


def percent_facts(facts: Iterable[Fact]) -> list[Fact]:
    return [fact for fact in facts if fact.kind is FactKind.PERCENT]


def carries_count(facts: Iterable[Fact], count: int) -> bool:
    """True if a fact has the stock count as value: the int itself or its text."""
    return any(
        (type(fact.value) is int and fact.value == count) or fact.value == str(count)
        for fact in facts
    )


class KeywordEmbeddings(Embeddings):
    """Local, deterministic double: a vector marks which vocabulary words a text contains.

    The last dimension is constant, so no vector is ever null. It records, in order, the
    document texts and the queries it receives.
    """

    def __init__(self) -> None:
        self.document_calls: list[list[str]] = []
        self.queries: list[str] = []

    @staticmethod
    def vector(text: str) -> list[float]:
        lowered = text.lower()
        return [1.0 if word in lowered else 0.0 for word in VOCABULARY] + [0.1]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.document_calls.append(list(texts))
        return [self.vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self.vector(text)


class ConstantEmbeddings(KeywordEmbeddings):
    """Every text gets the same vector: all similarities tie."""

    @staticmethod
    def vector(text: str) -> list[float]:
        return [1.0, 0.0]


class FavoriteEmbeddings(Embeddings):
    """Every query points one way. The document of the favorite product points the same way and
    ranks first; the others tie behind it, so the lower id comes first among them."""

    def __init__(self, favorite_name: str) -> None:
        # The indexed text starts with `<name>.` (F06 spec §6, Índice de produtos).
        self.favorite_prefix = f"{favorite_name}."

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [
            [1.0, 0.0] if text.startswith(self.favorite_prefix) else [0.6, 0.8] for text in texts
        ]

    def embed_query(self, text: str) -> list[float]:
        return [1.0, 0.0]


class FailingEmbeddings(Embeddings):
    """Fails every call with an error whose text carries the sentinel key."""

    def _fail(self) -> None:
        raise RuntimeError(f"provider error echoing {SENTINEL_KEY}")

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self._fail()
        return []

    def embed_query(self, text: str) -> list[float]:
        self._fail()
        return []


class FailingQueryEmbeddings(KeywordEmbeddings):
    """Embeds the documents and fails every query, with the sentinel key in the error text."""

    def embed_query(self, text: str) -> list[float]:
        raise RuntimeError(f"provider error echoing {SENTINEL_KEY}")


class BlockingFailingEmbeddings(FailingEmbeddings):
    """Blocks every call until `gate` is set, then fails: a provider that never answers."""

    def __init__(self, gate: threading.Event) -> None:
        self.gate = gate
        self.entered = threading.Event()

    def _fail(self) -> None:
        self.entered.set()
        self.gate.wait()
        super()._fail()


def keyword_service(store: DataStore) -> tuple[CatalogService, KeywordEmbeddings]:
    """The catalog service over `store` and an index of its products with a new keyword double."""
    embeddings = KeywordEmbeddings()
    index = build_product_index(store.products(), embeddings)
    return CatalogService(store, index), embeddings
