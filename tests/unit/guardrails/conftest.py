"""Fixtures of the guardrails tests (F09): the data store loaded once from a copy of `data/`, the
facts of the PRD and the store doubles.

Expected values come from the PRD and the raw CSVs, never from the code under test. The full name
of customer 2 is read from the copy at run time and never written or printed (Regra 29).
"""

from __future__ import annotations

import csv
import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from sustenido_sdr.data.models import PersonalIdentifiers
from sustenido_sdr.data.store import DataStore, load_data_store
from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.guardrails.guard import Guardrails
from sustenido_sdr.router.models import Entities, Intent, RoutingResult
from tests.conftest import DATA_DIR

CUSTOMERS_FILE = "desafio_tecnico_ai_eng - customers.csv"


def price_fact(value: str, label: str, source: str) -> Fact:
    return Fact(kind=FactKind.PRICE, value=Decimal(value), label=label, source=source)


def routing(message: str, *intents: str, **entities: str | int | None) -> RoutingResult:
    """The routing of the contract: confidence 0.9, one model call, the message as masked."""
    return RoutingResult(
        intents=tuple(Intent(name) for name in intents),
        confidence=0.9,
        entities=Entities(**entities),
        model_calls=1,
        masked_message=message,
    )


# The facts of the contract (F09 contract, Prerequisites), with the values of the PRD.
GD20_FACTS = (
    price_fact("2199.00", "preço do Takamine GD20", "products.csv:95"),
    price_fact("2089.05", "preço no PIX", "products.csv:95"),
)
MARTIN_FACTS = (
    price_fact("11499.00", "preço do Martin D-28", "products.csv:93"),
    price_fact("10924.05", "preço no PIX", "products.csv:93"),
)
BASS_4X_FACT = price_fact("7157.00", "preço do Music Man Bass 4X Electric Bass", "products.csv:138")
REGRET_FACT = Fact(
    kind=FactKind.POLICY,
    value=(
        "O cliente pode solicitar a devolução em até 7 (sete) dias corridos após o recebimento "
        "do produto, sem necessidade de justificativa. O reembolso será realizado na mesma forma "
        "de pagamento original em até 10 dias úteis."
    ),
    label="política de arrependimento",
    source="manual §4.1",
)
CAMPAIGNS_FACT = Fact(
    kind=FactKind.POLICY,
    value=(
        "Black Friday (Novembro): descontos de 15% a 30% em todo o catálogo. Aniversário da Loja "
        "(Agosto): descontos de 10% a 25% em itens selecionados."
    ),
    label="campanhas da loja",
    source="manual §6.1",
)
OHANA_FACTS = (
    Fact(
        kind=FactKind.PERCENT,
        value=Decimal("20"),
        label="desconto da promoção do Ohana CK-20",
        source="promotions.csv:14",
    ),
    price_fact("439.20", "preço promocional do Ohana CK-20", "products.csv:121"),
)


class CountingStore:
    """The real store, counting the reads of the personal identifiers."""

    def __init__(self, store: DataStore) -> None:
        self._store = store
        self.identifier_reads = 0

    def __getattr__(self, name: str) -> object:
        return getattr(self._store, name)

    def personal_identifiers(self) -> PersonalIdentifiers:
        self.identifier_reads += 1
        return self._store.personal_identifiers()


@pytest.fixture(scope="session")
def data_dir_copy(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`, made once per session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("guardrails-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def store(data_dir_copy: Path) -> DataStore:
    """The real data, loaded once per session from the copy."""
    return load_data_store(data_dir_copy)


@pytest.fixture(scope="session")
def guardrails(store: DataStore) -> Guardrails:
    return Guardrails(store)


@pytest.fixture(scope="session")
def customer_2_name(data_dir_copy: Path) -> str:
    """The full name of customer 2 (owner of order 8), read from the copy of the raw CSV."""
    with (data_dir_copy / CUSTOMERS_FILE).open(encoding="utf-8", newline="") as stream:
        return next(row["name"] for row in csv.DictReader(stream) if row["customer_id"] == "2")
