"""The facts of F06, F07 and F08 through the validator of F09 (PRD §9, Cross-Feature).

No LLM and no network: the real services over a copy of `data/`, a real F11 in a temporary
directory, a fixed clock and the keyword embeddings double of the other tests. A reply made of the
canonical forms of a set of facts must be approved (Regra 2), the same reply with one value swapped
must not, and the safe text of each set must be approved too.

Expected values come from the raw CSVs (the oracle) and from the facts themselves; no failure
message prints a customer value: only the id of the product, the order or the topic.
"""

from __future__ import annotations

import shutil
from decimal import Decimal
from pathlib import Path

import pytest

from sustenido_sdr.catalog.models import CatalogOutcome, CatalogRequest
from sustenido_sdr.clock import FixedClock
from sustenido_sdr.data.store import DataStore, load_data_store
from sustenido_sdr.facts import Fact, FactKind, format_brl, format_installments
from sustenido_sdr.guardrails import Guardrails, ViolationKind, safe_text
from sustenido_sdr.orders import OrderLookup, OrderOutcome
from sustenido_sdr.policies import build_policy_index, parse_policy_manual
from sustenido_sdr.session.attempts import OrderAttemptStore
from sustenido_sdr.session.store import SessionStore
from sustenido_sdr.store_info import StoreInfo, StoreInfoTopic
from tests.conftest import DATA_DIR
from tests.unit.catalog.helpers import keyword_service
from tests.unit.data.helpers import read_rows
from tests.unit.store_info.conftest import KEYWORD_THRESHOLD, KeywordEmbeddings, clock_at

PRODUCT_COUNT = 65
ORDER_COUNT = 20
# The reply is made of the canonical forms only: no label, no sentence around them.
SEPARATOR = "; "
OPEN_INSTANT = "2026-11-04T10:00"  # Wednesday, inside the opening hours
CLOSED_INSTANT = "2026-11-07T14:00"  # Saturday, after the store closed
STORE_QUESTION = "como funciona o frete e o pagamento?"
# Shipping variants: the metropolitan fee, free shipping and another city.
SHIPPING_CASES = (
    ("metro-fee", Decimal("300.00"), "Campo Grande"),
    ("metro-free", Decimal("800.00"), "Campo Grande"),
    ("other-city", Decimal("300.00"), "Dourados"),
)
ORDER_CLOCK = FixedClock(clock_at(OPEN_INSTANT).now())
# A swapped value moves by this step, until it is found nowhere in the reply.
MONEY_STEP = Decimal("1.11")
MAX_STEPS = 50

FactSets = dict[str, tuple[Fact, ...]]


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A copy of `data/`; the versioned files are never touched."""
    target = tmp_path_factory.mktemp("through-guardrails") / "data"
    shutil.copytree(DATA_DIR, target)
    return target


@pytest.fixture(scope="module")
def store(data_dir: Path) -> DataStore:
    return load_data_store(data_dir)


@pytest.fixture(scope="module")
def guardrails(store: DataStore) -> Guardrails:
    return Guardrails(store)


@pytest.fixture(scope="module")
def product_sets(store: DataStore) -> FactSets:
    """The facts F06 gives for each product asked by name (detail format), by product id."""
    service, _ = keyword_service(store)
    sets: FactSets = {}
    for product in store.products():
        answer = service.answer(CatalogRequest(message=product.name, product=product.name))
        assert answer.outcome is CatalogOutcome.PRODUCT, f"product {product.product_id}"
        assert answer.items[0].product_id == product.product_id
        sets[f"product {product.product_id}"] = answer.facts
    promotions = service.answer(CatalogRequest(message="tem promoção?"))
    assert promotions.outcome is CatalogOutcome.PROMOTIONS
    sets["promotions"] = promotions.facts
    return sets


@pytest.fixture(scope="module")
def order_sets(
    store: DataStore, data_dir: Path, tmp_path_factory: pytest.TempPathFactory
) -> FactSets:
    """The level 2 facts F07 gives for each order, with the phone of its owner (CSV oracle)."""
    history = tmp_path_factory.mktemp("through-guardrails-history")
    sessions = SessionStore(history, ORDER_CLOCK)
    lookup = OrderLookup(store, sessions, OrderAttemptStore(history, ORDER_CLOCK), ORDER_CLOCK)
    phones = {row["customer_id"]: row["phone"] for row in read_rows(data_dir, "customers")}
    sets: FactSets = {}
    for row in read_rows(data_dir, "orders"):
        order_id = int(row["order_id"])
        result = lookup.lookup(
            sessions.create_session(), order_id=order_id, phone=phones[row["customer_id"]]
        )
        assert result.outcome is OrderOutcome.LEVEL_2, f"order {order_id}"
        sets[f"order {order_id}"] = result.facts
    return sets


@pytest.fixture(scope="module")
def store_info_sets(policy_pages: tuple[str, ...]) -> FactSets:
    """The facts F08 gives for each topic, open and closed, and for the shipping variants."""
    manual = parse_policy_manual(policy_pages)
    index = build_policy_index(manual, KeywordEmbeddings(), min_similarity=KEYWORD_THRESHOLD)
    sets: FactSets = {}
    for name, instant in (("open", OPEN_INSTANT), ("closed", CLOSED_INSTANT)):
        service = StoreInfo(manual, index, clock_at(instant))
        for topic in StoreInfoTopic:
            sets[f"{topic.value} {name}"] = service.answer(STORE_QUESTION, topic).facts
    service = StoreInfo(manual, index, clock_at(OPEN_INSTANT))
    for name, total, destination in SHIPPING_CASES:
        answer = service.answer(
            STORE_QUESTION, StoreInfoTopic.SHIPPING, order_total=total, destination=destination
        )
        sets[f"shipping {name}"] = answer.facts
    return sets


def reply_of(facts: tuple[Fact, ...]) -> str:
    """A reply made of the canonical forms of the facts."""
    return SEPARATOR.join(fact.canonical for fact in facts)


def extras_of(key: str) -> tuple[str, ...]:
    """The order number is no fact: F05 hands it to F09 as `pedido <n>` (F09 spec, Suposição 12)."""
    return (f"pedido {key.removeprefix('order ')}",) if key.startswith("order ") else ()


def reply_with_number(key: str, facts: tuple[Fact, ...]) -> str:
    extras = extras_of(key)
    return f"{extras[0].capitalize()}: {reply_of(facts)}" if extras else reply_of(facts)


def other_value(fact: Fact, reply: str) -> str:
    """The canonical form of another value of the same kind, found nowhere in the reply."""
    for step in range(1, MAX_STEPS):
        if fact.kind is FactKind.INSTALLMENTS:
            count = fact.value - step if fact.value - step >= 1 else fact.value + step
            text = format_installments(count)
        else:
            text = format_brl(fact.value + MONEY_STEP * step)
        if text not in reply:
            return text
    raise AssertionError("no other value found")


def approved_failures(guardrails: Guardrails, sets: FactSets) -> list[str]:
    """The keys of the sets whose reply of canonical forms is not approved."""
    return [
        key
        for key, facts in sets.items()
        if guardrails.validate(
            reply_with_number(key, facts), facts=facts, extra_values=extras_of(key)
        ).violations
    ]


def swap_failures(guardrails: Guardrails, sets: FactSets, label: str) -> tuple[int, list[str]]:
    """The number of replies swapped on the fact with that label, and the keys not rejected."""
    checked = 0
    accepted = []
    for key, facts in sets.items():
        for fact in (f for f in facts if f.label == label):
            reply = reply_with_number(key, facts)
            swapped = reply.replace(fact.canonical, other_value(fact, reply))
            assert swapped != reply, key
            checked += 1
            result = guardrails.validate(swapped, facts=facts, extra_values=extras_of(key))
            if not any(v.kind is ViolationKind.VALUE_NOT_ALLOWED for v in result.violations):
                accepted.append(key)
    return checked, accepted


# --- the replies of canonical forms are approved ---


def test_the_sets_cover_the_data(product_sets: FactSets, order_sets: FactSets) -> None:
    assert len([key for key in product_sets if key != "promotions"]) == PRODUCT_COUNT
    assert len(order_sets) == ORDER_COUNT
    assert all(facts for facts in [*product_sets.values(), *order_sets.values()])


def test_canonical_forms_of_the_65_products_are_approved(
    guardrails: Guardrails, product_sets: FactSets
) -> None:
    assert approved_failures(guardrails, product_sets) == []


def test_canonical_forms_of_the_20_orders_are_approved(
    guardrails: Guardrails, order_sets: FactSets
) -> None:
    assert approved_failures(guardrails, order_sets) == []


def test_canonical_forms_of_the_store_info_topics_are_approved(
    guardrails: Guardrails, store_info_sets: FactSets
) -> None:
    assert len(store_info_sets) == 2 * len(StoreInfoTopic) + len(SHIPPING_CASES)
    assert approved_failures(guardrails, store_info_sets) == []


# --- negative control: the same reply with a value swapped is rejected ---


@pytest.mark.parametrize(
    "label",
    [
        "preço",
        "preço no PIX",
        "valor da parcela",
        "parcelamento máximo sem juros",
        "preço original",
        "preço promocional",
        "desconto da promoção",
    ],
)
def test_a_swapped_value_in_a_catalog_reply_is_rejected(
    guardrails: Guardrails, product_sets: FactSets, label: str
) -> None:
    checked, accepted = swap_failures(guardrails, product_sets, label)
    assert checked > 0
    assert accepted == []


def test_a_swapped_total_in_an_order_reply_is_rejected(
    guardrails: Guardrails, order_sets: FactSets
) -> None:
    checked, accepted = swap_failures(guardrails, order_sets, "total do pedido")
    assert checked == ORDER_COUNT
    assert accepted == []


@pytest.mark.parametrize(
    ("key", "original", "swapped"),
    [
        ("payment open", "12x", "11x"),
        ("payment open", "5% de desconto", "7% de desconto"),
        ("payment open", "R$ 80,00", "R$ 90,00"),
        ("shipping metro-fee", "R$ 35,00", "R$ 36,00"),
        ("hours open", "09:00", "09:30"),
    ],
)
def test_a_swapped_value_in_a_store_info_reply_is_rejected(
    guardrails: Guardrails, store_info_sets: FactSets, key: str, original: str, swapped: str
) -> None:
    facts = store_info_sets[key]
    reply = reply_of(facts)
    assert original in reply
    assert guardrails.validate(reply, facts=facts).violations == ()
    result = guardrails.validate(reply.replace(original, swapped), facts=facts)
    assert any(v.kind is ViolationKind.VALUE_NOT_ALLOWED for v in result.violations)


# --- the safe text of each set is approved ---


def test_safe_text_of_each_set_is_approved(
    guardrails: Guardrails,
    product_sets: FactSets,
    order_sets: FactSets,
    store_info_sets: FactSets,
) -> None:
    sets = {**product_sets, **order_sets, **store_info_sets}
    failures = [
        key
        for key, facts in sets.items()
        if guardrails.validate(
            safe_text(facts), facts=facts, extra_values=extras_of(key)
        ).violations
    ]
    assert failures == []


def test_safe_text_with_a_swapped_price_is_rejected(
    guardrails: Guardrails, product_sets: FactSets
) -> None:
    facts = product_sets["product 95"]
    price = next(fact for fact in facts if fact.label == "preço")
    text = safe_text(facts)
    assert price.canonical in text
    swapped = text.replace(price.canonical, other_value(price, text))
    result = guardrails.validate(swapped, facts=facts)
    assert any(v.kind is ViolationKind.VALUE_NOT_ALLOWED for v in result.violations)
