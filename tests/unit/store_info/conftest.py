"""Fixtures of the store information tests (F08 spec §7): the checked manual of the F03, index
doubles and a fixed clock. No subprocess and no real wait: the suite without LLM has a budget.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence

import pytest
from langchain_core.embeddings import Embeddings

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.config import parse_reference_date
from sustenido_sdr.facts import Fact
from sustenido_sdr.policies import (
    PolicyIndex,
    PolicyManual,
    PolicyPassage,
    build_policy_index,
    parse_policy_manual,
)
from sustenido_sdr.store_info import StoreInfo, StoreInfoAnswer

# Wednesday, inside the opening hours: the default clock of the contract items.
DEFAULT_INSTANT = "2026-11-04T10:00"
STUB_SIMILARITY = 0.9
KEYWORD_THRESHOLD = 0.5
# The vocabulary of the F03 test double (test_policy_index.py), "horário" included.
VOCABULARY = (
    "horário",
    "whatsapp",
    "pix",
    "pagamento",
    "frete",
    "garantia",
    "devolução",
    "troca",
    "defeito",
    "prazo",
    "dias",
    "promoç",
)
_PERCENT = re.compile(r"\d+(?:[.,]\d+)?\s*%")


def clock_at(instant: str = DEFAULT_INSTANT) -> FixedClock:
    """The fixed clock of the F01 at an instant written like `REFERENCE_DATE`."""
    return FixedClock(parse_reference_date(instant))


class StubIndex:
    """Stands in for the F03 index: for any query, the chunks of the chosen sections, in the given
    order, with similarity 0.9; it records the queries. No sections: an empty list."""

    def __init__(self, manual: PolicyManual, sections: Sequence[str] = ()) -> None:
        self.passages = [
            PolicyPassage(
                section=chunk.section,
                title=chunk.title,
                page=chunk.page,
                text=chunk.text,
                score=STUB_SIMILARITY,
            )
            for chunk in (manual.chunk(section) for section in sections)
        ]
        self.queries: list[str] = []

    def search(
        self, query: str, *, k: int = 4, min_similarity: float | None = None
    ) -> list[PolicyPassage]:
        self.queries.append(query)
        return list(self.passages)


class KeywordEmbeddings(Embeddings):
    """Local, deterministic double in the pattern of the F03 tests: a vector marks which
    vocabulary words a text contains, plus a constant dimension so no vector is ever null. It
    records the queries it receives."""

    def __init__(self) -> None:
        self.queries: list[str] = []

    @staticmethod
    def _vector(text: str) -> list[float]:
        lowered = text.lower()
        return [1.0 if word in lowered else 0.0 for word in VOCABULARY] + [0.1]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.queries.append(text)
        return self._vector(text)


@pytest.fixture(scope="session")
def manual(policy_pages: tuple[str, ...]) -> PolicyManual:
    """The checked manual, parsed once from the pages the F03 extraction read (no new read)."""
    return parse_policy_manual(policy_pages)


@pytest.fixture(scope="module")
def keyword_embeddings() -> KeywordEmbeddings:
    return KeywordEmbeddings()


@pytest.fixture(scope="module")
def keyword_index(manual: PolicyManual, keyword_embeddings: KeywordEmbeddings) -> PolicyIndex:
    """The real F03 index over the manual, with the keyword double and threshold 0.5."""
    return build_policy_index(manual, keyword_embeddings, min_similarity=KEYWORD_THRESHOLD)


@pytest.fixture
def stub_index(manual: PolicyManual) -> StubIndex:
    """The index of the items by default: the double without chunks."""
    return StubIndex(manual)


@pytest.fixture
def service(manual: PolicyManual, stub_index: StubIndex) -> StoreInfo:
    """The service of the items by default: the manual, the empty double and the default clock."""
    return StoreInfo(manual, stub_index, clock_at())


def facts_from(answer: StoreInfoAnswer, source: str) -> list[Fact]:
    return [fact for fact in answer.facts if fact.source == source]


def has_all(text: str, parts: Iterable[str]) -> bool:
    return all(part in text for part in parts)


def percents(text: str) -> list[str]:
    """Every percentage written in the text ("5%", "15% a 30%" gives "15%" and "30%")."""
    return _PERCENT.findall(text)
