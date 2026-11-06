"""Product facts in two formats, availability phrases and specs in Portuguese.

Zona vermelha (Regras 3, 4 e 5): the availability comes from F02, the promotion only applies to an
`available` product, without the PIX on top, and no fact carries or derives from the stock.
Oracle: the raw CSVs and the tables of the F06 spec (§6).
"""

from __future__ import annotations

import dataclasses
import re
from decimal import Decimal
from types import MappingProxyType

import pytest

from sustenido_sdr.catalog.product_facts import (
    applied_promotion,
    availability_phrase,
    detail_facts,
    summary_facts,
)
from sustenido_sdr.data.models import Availability
from sustenido_sdr.data.store import DataStore
from sustenido_sdr.facts import Fact, FactKind
from tests.unit.catalog.helpers import by_label, canonical, labels, raw_price, raw_product

SUMMARY_LABELS = ["produto", "categoria", "disponibilidade"]
PROMOTION_TRIO = ["preço original", "desconto da promoção", "preço promocional"]
PRICE_LABELS = {
    "preço",
    "preço original",
    "desconto da promoção",
    "preço promocional",
    "preço no PIX",
    "desconto do PIX",
    "parcelamento máximo sem juros",
    "valor da parcela",
}
SPEC_LABELS_95 = [
    "tampo",
    "fundo e laterais",
    "braço",
    "cordas",
    "escala",
    "eletroacústico",
    "cor",
]
PHRASES = {
    Availability.AVAILABLE: "disponível no momento",
    Availability.OUT_OF_STOCK: "temporariamente indisponível",
    Availability.DISCONTINUED: "não faz mais parte do catálogo",
    Availability.COMING_SOON: "ainda não está disponível para venda",
}
SOURCE = re.compile(r"(products|categories|promotions)\.csv:[0-9]+|manual §3")


def _facts(store: DataStore, product_id: int, *, detail: bool) -> tuple[Fact, ...]:
    product = store.get_product(product_id)
    assert product is not None
    promotion = store.active_promotion(product_id)
    build = detail_facts if detail else summary_facts
    return build(product, promotion)


def test_availability_phrases() -> None:
    for availability, phrase in PHRASES.items():
        assert availability_phrase(availability) == phrase


def test_summary_of_available_product_without_promotion(store: DataStore) -> None:
    facts = _facts(store, 95, detail=False)
    assert labels(facts) == [*SUMMARY_LABELS, "preço"]
    found = by_label(facts)
    assert found["produto"].value == raw_product(95)["name"]
    assert found["categoria"].value == "Violões"
    assert found["disponibilidade"].value == "disponível no momento"
    assert found["preço"].value == raw_price(95)
    assert [fact.kind for fact in facts] == [
        FactKind.NAME,
        FactKind.NAME,
        FactKind.STOCK,
        FactKind.PRICE,
    ]
    assert [fact.source for fact in facts] == [
        "products.csv:95",
        "categories.csv:5",
        "products.csv:95",
        "products.csv:95",
    ]


def test_product_without_loaded_category_has_no_category_fact(store: DataStore) -> None:
    product = dataclasses.replace(store.get_product(95), category_name=None)
    assert labels(summary_facts(product, None)) == ["produto", "disponibilidade", "preço"]


def test_summary_with_active_promotion_has_the_trio_and_no_pix(store: DataStore) -> None:
    facts = _facts(store, 121, detail=False)
    assert labels(facts) == [*SUMMARY_LABELS, *PROMOTION_TRIO]
    assert canonical(facts)["preço original"] == "R$ 549,00"
    assert canonical(facts)["desconto da promoção"] == "20%"
    assert canonical(facts)["preço promocional"] == "R$ 439,20"
    found = by_label(facts)
    assert found["preço original"].source == "products.csv:121"
    assert found["desconto da promoção"].source == "promotions.csv:14"
    assert found["preço promocional"].source == "promotions.csv:14"


def test_detail_adds_pix_installments_and_specs(store: DataStore) -> None:
    facts = _facts(store, 95, detail=True)
    assert labels(facts) == [
        *SUMMARY_LABELS,
        "preço",
        "preço no PIX",
        "desconto do PIX",
        "parcelamento máximo sem juros",
        "valor da parcela",
        *SPEC_LABELS_95,
    ]
    found = by_label(facts)
    assert found["preço no PIX"].value == Decimal("2089.05")
    assert found["desconto do PIX"].value == Decimal("5")
    assert found["desconto do PIX"].source == "manual §3"
    assert found["parcelamento máximo sem juros"].value == 12
    assert found["valor da parcela"].value == Decimal("183.25")
    assert found["valor da parcela"].source == "products.csv:95"


def test_detail_with_promotion_installs_on_the_promotional_price(store: DataStore) -> None:
    facts = _facts(store, 121, detail=True)
    found = canonical(facts)
    assert labels(facts)[:6] == [*SUMMARY_LABELS, *PROMOTION_TRIO]
    assert (found["parcelamento máximo sem juros"], found["valor da parcela"]) == ("5x", "R$ 87,84")
    assert by_label(facts)["valor da parcela"].source == "promotions.csv:14"
    assert "preço no PIX" not in found
    assert "desconto do PIX" not in found
    assert "preço" not in found


@pytest.mark.parametrize(
    ("product_id", "availability"),
    [
        (96, Availability.OUT_OF_STOCK),
        (113, Availability.DISCONTINUED),
        (130, Availability.COMING_SOON),
        (136, Availability.DISCONTINUED),
    ],
)
def test_unavailable_product_has_no_price_facts(
    store: DataStore, product_id: int, availability: Availability
) -> None:
    for detail in (False, True):
        facts = _facts(store, product_id, detail=detail)
        assert canonical(facts)["disponibilidade"] == PHRASES[availability]
        assert not PRICE_LABELS & set(labels(facts))
        assert all(fact.kind in {FactKind.NAME, FactKind.STOCK} for fact in facts)


def test_promotion_is_dropped_when_not_available(store: DataStore) -> None:
    # Product 127 with no stock, in memory: F02 makes it `out_of_stock` (Regra 3), and its
    # promotion 12 stays active in the data.
    product = dataclasses.replace(
        store.get_product(127), stock_quantity=0, availability=Availability.OUT_OF_STOCK
    )
    promotion = store.active_promotion(127)
    assert promotion is not None and promotion.is_active
    assert applied_promotion(product, promotion) is None
    for build in (summary_facts, detail_facts):
        facts = build(product, promotion)
        assert not PRICE_LABELS & set(labels(facts))
        assert "10%" not in canonical(facts).values()
        assert "R$ 323,10" not in canonical(facts).values()


def test_only_an_active_promotion_on_an_available_product_applies(store: DataStore) -> None:
    product = store.get_product(121)
    promotion = store.active_promotion(121)
    assert applied_promotion(product, promotion) == promotion
    assert applied_promotion(product, None) is None
    inactive = dataclasses.replace(promotion, is_active=False)
    assert applied_promotion(product, inactive) is None
    assert labels(summary_facts(product, inactive)) == [*SUMMARY_LABELS, "preço"]


def test_stock_quantity_never_changes_facts(store: DataStore) -> None:
    for product in store.products():
        promotion = store.active_promotion(product.product_id)
        restocked = dataclasses.replace(product, stock_quantity=product.stock_quantity + 7)
        for build in (summary_facts, detail_facts):
            assert build(restocked, promotion) == build(product, promotion), product.product_id


@pytest.mark.parametrize(
    ("product_id", "specs"),
    [
        (
            95,
            [
                ("tampo", "Cedro Sólido"),
                ("fundo e laterais", "Sapele"),
                ("braço", "Mogno"),
                ("cordas", "aço"),
                ("escala", "650mm"),
                ("eletroacústico", "não"),
                ("cor", "Natural"),
            ],
        ),
        (139, [("cascos", "Maple"), ("peças", "5"), ("ferragens", "incluídas"), ("cor", "Blue")]),
        (
            142,
            [("teclas", "61"), ("tipo", "sintetizador"), ("polifonia", "128"), ("cor", "Black")],
        ),
        (136, [("corpo", "Ash"), ("braço", "Maple"), ("cordas", "4"), ("cor", "Red")]),
    ],
)
def test_specs_are_shown_in_portuguese(
    store: DataStore, product_id: int, specs: list[tuple[str, str]]
) -> None:
    facts = _facts(store, product_id, detail=True)
    shown = [(fact.label, fact.value) for fact in facts if fact.label in dict(specs)]
    assert shown == specs
    assert all(
        fact.kind is FactKind.NAME and fact.source == f"products.csv:{product_id}"
        for fact in facts
        if fact.label in dict(specs)
    )


def test_unknown_spec_key_and_value_stay_as_they_are(store: DataStore) -> None:
    product = dataclasses.replace(
        store.get_product(119),
        specs=MappingProxyType({"weight": "2kg", "electronics": "maybe", "strings": "nylon"}),
    )
    tail = [(fact.label, fact.value) for fact in detail_facts(product, None)][-3:]
    assert tail == [("weight", "2kg"), ("eletroacústico", "maybe"), ("cordas", "nylon")]


def test_every_fact_follows_the_fact_contract(store: DataStore) -> None:
    for product in store.products():
        for detail in (False, True):
            for fact in _facts(store, product.product_id, detail=detail):
                assert isinstance(fact, Fact)
                assert SOURCE.fullmatch(fact.source), fact.source
                if fact.kind in {FactKind.PRICE, FactKind.PERCENT}:
                    assert isinstance(fact.value, Decimal)
                elif fact.kind is FactKind.INSTALLMENTS:
                    assert type(fact.value) is int
                else:
                    assert fact.kind in {FactKind.NAME, FactKind.STOCK}
                    assert isinstance(fact.value, str)
                assert fact.canonical
