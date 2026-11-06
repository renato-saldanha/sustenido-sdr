"""Fixtures of the order lookup tests (F07): the data loaded once, a temporary history per test,
a fixed clock, the F11 stores, the lookup over them and the raw CSV oracle.

Expected values come from the raw CSVs (read with `csv`, never with the code under test) and from
the PRD. The phones written here are only the fictitious ones the PRD cites; any other phone is
read from the CSV of the data copy when the test runs. No failure message prints a personal value:
only the order number and the kind of data.
"""

from __future__ import annotations

import re
import shutil
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import pytest

from sustenido_sdr.clock import APP_TZ, FixedClock
from sustenido_sdr.data.models import Order
from sustenido_sdr.data.store import DataStore, load_data_store
from sustenido_sdr.orders import OrderLookup, OrderLookupResult
from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.store import SessionStore
from tests.conftest import DATA_DIR
from tests.unit.data.helpers import Row, read_rows
from tests.unit.session.conftest import read_raw

ORDER_IDS = range(1, 21)
NOW = datetime(2026, 10, 31, 10, 0, tzinfo=APP_TZ)
NOW_ISO = "2026-10-31T10:00:00-04:00"
# Fictitious phones cited by the PRD (Regra 29).
CUSTOMER_2_PHONE = "(67) 99654-7821"  # owner of order 8
CUSTOMER_14_PHONE = "(67) 99789-0123"  # owner of order 7
UNREGISTERED_PHONE = "(67) 99789-0124"  # no customer has it
# Particles that do not count as a surname: the tracking reminder says "da Jadlog".
NAME_PARTICLES = frozenset({"da", "de", "do", "das", "dos", "e"})


@pytest.fixture(scope="session")
def data_copy_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`, made once per test session; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("orders-data") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="session")
def data_store(data_copy_dir: Path) -> DataStore:
    """The F02 store over the copy, loaded once: it is read-only, so the tests share it."""
    return load_data_store(data_copy_dir)


@pytest.fixture(scope="session")
def raw_orders(data_copy_dir: Path) -> dict[int, Row]:
    """The rows of the orders CSV of the copy, by order number."""
    return {int(row["order_id"]): row for row in read_rows(data_copy_dir, "orders")}


@dataclass(frozen=True, repr=False)
class Owner:
    """The owner of an order, read from the raw CSVs. `repr` hides the personal values, so an
    assertion that fails never prints them."""

    customer_id: int
    full_name: str
    email: str
    city: str
    phone: str

    def __repr__(self) -> str:
        return f"Owner(customer_id={self.customer_id})"


@pytest.fixture(scope="session")
def owners(data_copy_dir: Path) -> dict[int, Owner]:
    """The owner of each order, by order number (orders CSV joined to the customers CSV)."""
    customers = {row["customer_id"]: row for row in read_rows(data_copy_dir, "customers")}
    result = {}
    for row in read_rows(data_copy_dir, "orders"):
        customer = customers[row["customer_id"]]
        result[int(row["order_id"])] = Owner(
            customer_id=int(customer["customer_id"]),
            full_name=customer["name"],
            email=customer["email"],
            city=customer["city"],
            phone=customer["phone"],
        )
    return result


@pytest.fixture
def history_dir(tmp_path: Path) -> Path:
    """An empty history directory, new in each test."""
    path = tmp_path / "history"
    path.mkdir()
    return path


@pytest.fixture
def clock() -> FixedClock:
    """One fixed clock for the lookup and the F11 stores: 31/10/2026 10:00 (-04:00)."""
    return FixedClock(NOW)


@pytest.fixture
def sessions(history_dir: Path, clock: FixedClock) -> SessionStore:
    return SessionStore(history_dir, clock)


@pytest.fixture
def attempts(history_dir: Path, clock: FixedClock) -> OrderAttemptStore:
    return OrderAttemptStore(history_dir, clock)


@pytest.fixture
def lookup(
    data_store: DataStore, sessions: SessionStore, attempts: OrderAttemptStore, clock: FixedClock
) -> OrderLookup:
    return OrderLookup(data_store, sessions, attempts, clock)


@pytest.fixture
def session_id(sessions: SessionStore) -> str:
    """The session S: new, not verified, no pending order and no wrong attempts."""
    return sessions.create_session()


def order_of(data_store: DataStore, order_id: int) -> Order:
    order = data_store.get_order(order_id)
    assert order is not None, f"order {order_id} missing from the data"
    return order


def raw_state(history_dir: Path, session_id: str) -> dict:
    """`sessions/<id>.state.json` as plain JSON, read without any code of the package."""
    return read_raw(history_dir / "sessions" / f"{session_id}.state.json")


def recorded_attempts(history_dir: Path) -> dict:
    """The `orders` of `order_attempts.json` as plain JSON; empty when the file does not exist."""
    path = history_dir / "order_attempts.json"
    return read_raw(path)["orders"] if path.exists() else {}


def facts_by_label(result: OrderLookupResult) -> dict[str, list[str]]:
    """The canonical forms of the result's facts, grouped by label, in order."""
    grouped: dict[str, list[str]] = {}
    for fact in result.facts:
        grouped.setdefault(fact.label, []).append(fact.canonical)
    return grouped


def kinds_of(result: OrderLookupResult) -> list[str]:
    return [fact.kind.value for fact in result.facts]


def level_1_view(result: OrderLookupResult) -> list[tuple[str, str]]:
    return [(fact.kind.value, fact.canonical) for fact in result.facts]


def result_texts(result: OrderLookupResult) -> list[str]:
    """The canonical forms, labels and sources of every fact, plus the `repr` of the result."""
    texts = [text for fact in result.facts for text in (fact.canonical, fact.label, fact.source)]
    return [*texts, repr(result)]


def fold(text: str) -> str:
    """Lower case, without accents."""
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def words(text: str) -> set[str]:
    """Whole words of the text, compared without case or accents."""
    return set(re.findall(r"\w+", fold(text)))


def name_tokens(full_name: str) -> set[str]:
    return words(full_name) - NAME_PARTICLES


def contains_phone(text: str, phone: str) -> bool:
    """The phone's 11 digits, or its last 9, in the text without spaces, dots, hyphens or
    parentheses."""
    digits = re.sub(r"\D", "", phone)
    stripped = re.sub(r"[\s.()-]", "", text)
    return digits in stripped or digits[-9:] in stripped


def contact_findings(texts: list[str], owner: Owner) -> list[str]:
    """The kinds of the owner's contact data (e-mail, city, phone) found in the texts."""
    found = []
    if any(fold(owner.email) in fold(text) for text in texts):
        found.append("e-mail")
    if any(fold(owner.city) in fold(text) for text in texts):
        found.append("city")
    if any(contains_phone(text, owner.phone) for text in texts):
        found.append("phone")
    return found
