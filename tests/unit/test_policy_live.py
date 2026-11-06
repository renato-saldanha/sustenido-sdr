"""The index and its search with the real Gemini embeddings (SVC-INDEX-02, SVC-RETRIEVE-05 to 07).

Marker `live`: needs `GOOGLE_API_KEY` and network, and is skipped with a notice without them. The
module wraps the embeddings to count what is sent to the model and fails above the cost ceiling
(Regra 26). `test_threshold_separates_policy_and_unrelated_queries` is the calibration of the
default `POLICY_MIN_SIMILARITY` (F03 spec §3): run it with `-s` to see the table of similarities.
"""

from __future__ import annotations

import shutil
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from langchain_core.embeddings import Embeddings

from sustenido_sdr.config import DEFAULT_POLICY_MIN_SIMILARITY, load_settings
from sustenido_sdr.policies import PolicyIndex, build_policy_index, load_policy_manual
from sustenido_sdr.providers import build_embeddings
from tests.conftest import DATA_DIR, REAL_GOOGLE_API_KEY

pytestmark = pytest.mark.live

# 25 chunks plus the 16 distinct calibration queries is 41; the ceiling leaves room for repeats.
MAX_EMBEDDING_INPUTS = 60
INDEX_BUDGET_SECONDS = 30

# (query, section it should find) from the calibration set of the F03 spec (§3).
POLICY_QUERIES = (
    ("prazo para devolver compra online", "4.1"),
    ("aceitam pix?", "3"),
    ("qual o horário de sábado?", "2"),
    ("qual o endereço da loja?", "1.2"),
    ("o frete é grátis em Campo Grande?", "5.1"),
    ("quanto tempo de garantia?", "8.1"),
    ("o produto veio com defeito, posso trocar?", "4.2"),
    ("como acompanho o código de rastreio?", "5.3"),
    ("a promoção acumula com o desconto do pix?", "6.2"),
    ("posso parcelar em quantas vezes?", "3.1"),
)
UNRELATED_QUERIES = (
    "previsão do tempo amanhã",
    "receita de bolo",
    "resultado do jogo",
    "qual a capital da França?",
    "me ensina a programar em Python",
    "qual o melhor filme do ano?",
)


class CountingEmbeddings(Embeddings):
    """Counts every input sent to the real embeddings model."""

    def __init__(self, inner: Embeddings) -> None:
        self._inner = inner
        self.inputs = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.inputs += len(texts)
        return self._inner.embed_documents(texts)

    def embed_query(self, text: str) -> list[float]:
        self.inputs += 1
        return self._inner.embed_query(text)


@dataclass(frozen=True)
class LiveIndex:
    index: PolicyIndex
    embeddings: CountingEmbeddings
    elapsed: float
    files_changed: bool


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    return {str(path): (path.stat().st_size, path.stat().st_mtime_ns) for path in root.rglob("*")}


@pytest.fixture(scope="module")
def live_index(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveIndex]:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("GOOGLE_API_KEY is not set: live policy index tests skipped")
    settings = load_settings(env_file=None, llm_mode="gemini", google_api_key=REAL_GOOGLE_API_KEY)
    counting = CountingEmbeddings(build_embeddings(settings))
    manual = load_policy_manual(DATA_DIR / "políticas_da_loja.pdf")
    workdir = tmp_path_factory.mktemp("live_workdir")
    shutil.copytree(DATA_DIR, workdir / "data")
    before = _snapshot(workdir)
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(workdir)
        started = time.monotonic()
        index = build_policy_index(manual, counting, min_similarity=DEFAULT_POLICY_MIN_SIMILARITY)
        elapsed = time.monotonic() - started
    yield LiveIndex(index, counting, elapsed, _snapshot(workdir) != before)


def test_index_builds_with_gemini_within_thirty_seconds(live_index: LiveIndex) -> None:
    assert len(live_index.index) == 25
    assert live_index.elapsed <= INDEX_BUDGET_SECONDS
    assert live_index.embeddings.inputs == 25
    # The index is in RAM only: the working directory, `data/` and the history got no file.
    assert not live_index.files_changed


def test_return_deadline_query_finds_section_4_1(
    live_index: LiveIndex,
) -> None:
    index = live_index.index
    passages = index.search("prazo para devolver compra online")
    assert "4.1" in [passage.section for passage in passages[:2]]
    assert all(passage.score >= DEFAULT_POLICY_MIN_SIMILARITY for passage in passages)


def test_pix_query_finds_section_3(
    live_index: LiveIndex,
) -> None:
    index = live_index.index
    passages = index.search("aceitam pix?")
    top_two = passages[:2]
    assert "3" in [passage.section for passage in top_two]
    payment = next(passage for passage in top_two if passage.section == "3")
    assert "5% de desconto sobre o preço de tabela" in payment.text


@pytest.mark.parametrize("query", UNRELATED_QUERIES[:3])
def test_unrelated_queries_return_empty_list(live_index: LiveIndex, query: str) -> None:
    index = live_index.index
    assert index.search(query) == []


def test_threshold_separates_policy_and_unrelated_queries(
    live_index: LiveIndex,
) -> None:
    index = live_index.index
    print("\nCalibration of POLICY_MIN_SIMILARITY (cosine similarity of the best chunk)")
    policy_best = []
    for query, expected in POLICY_QUERIES:
        passages = index.search(query, min_similarity=0.0)
        sections = [passage.section for passage in passages]
        rank = sections.index(expected) + 1 if expected in sections else None
        policy_best.append(passages[0].score)
        print(
            f"  policy    {passages[0].score:.4f}  top={sections[0]:<4} want={expected:<4} "
            f"rank={rank}  {query}"
        )
    unrelated_best = []
    for query in UNRELATED_QUERIES:
        passages = index.search(query, min_similarity=0.0)
        unrelated_best.append(passages[0].score)
        print(f"  unrelated {passages[0].score:.4f}  top={passages[0].section:<4}  {query}")
    s_unrelated, s_policy = max(unrelated_best), min(policy_best)
    midpoint = round((s_unrelated + s_policy) / 2, 2)
    print(f"  S_unrelated={s_unrelated:.4f}  S_policy={s_policy:.4f}  midpoint={midpoint}")
    assert s_unrelated < s_policy, "no separation: stop and report to the owner"
    assert s_unrelated < DEFAULT_POLICY_MIN_SIMILARITY <= s_policy


def test_embedding_budget_respected(
    live_index: LiveIndex,
) -> None:
    counting = live_index.embeddings
    assert counting.inputs <= MAX_EMBEDDING_INPUTS
