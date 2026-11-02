"""The catalog answer for a product cited by name (SVC-PRICE-*, SVC-ACTIVE-PROMOTION-*,
SVC-INACTIVE-PROMOTION-01, SVC-AVAILABILITY-*, SVC-QUANTITY-*).

Zona vermelha (Regras 3, 4, 5 e 6). Oracle: the PRD numbers (§6 F06, §9 F06) and the raw CSVs.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from pathlib import Path

import pytest

from sustenido_sdr.catalog.models import (
    CatalogAnswer,
    CatalogItem,
    CatalogOutcome,
    CatalogRequest,
    ItemRole,
)
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.models import Availability
from sustenido_sdr.data.store import load_data_store
from sustenido_sdr.facts import FactKind
from tests.unit.catalog.helpers import (
    UnusedIndex,
    canonical,
    carries_count,
    labels,
    percent_facts,
    raw_product,
)
from tests.unit.data.helpers import set_cell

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


def _ask(service: CatalogService, message: str, product: str) -> tuple[CatalogAnswer, CatalogItem]:
    """The answer and its `requested` item, which always comes first."""
    answer = service.answer(CatalogRequest(message, product=product))
    assert answer.outcome is CatalogOutcome.PRODUCT
    requested = [item for item in answer.items if item.role is ItemRole.REQUESTED]
    assert len(requested) == 1
    assert answer.items[0] is requested[0]
    return answer, requested[0]


def test_gd20_price_pix_and_installments(service: CatalogService) -> None:
    answer, item = _ask(service, "Quanto custa o Takamine GD20?", "Takamine GD20")
    assert len(answer.items) == 1
    assert (item.product_id, item.availability) == (95, Availability.AVAILABLE)
    values = canonical(item.facts)
    assert values["preço"] == "R$ 2.199,00"
    assert values["preço no PIX"] == "R$ 2.089,05"
    assert values["parcelamento máximo sem juros"] == "12x"
    assert values["valor da parcela"] == "R$ 183,25"
    assert [(f.label, f.canonical) for f in percent_facts(item.facts)] == [
        ("desconto do PIX", "5%")
    ]
    assert values["disponibilidade"] == "disponível no momento"
    stock = int(raw_product(95)["stock_quantity"])
    assert not carries_count(answer.facts, stock)
    assert answer.facts == item.facts
    assert answer.offer_handoff is False
    assert (answer.total, answer.remaining) == (None, None)


def test_installments_in_the_lower_tiers(service: CatalogService) -> None:
    _, shelby = _ask(service, "quanto custa o Shelby SU-21S?", "Shelby SU-21S")
    _, kala = _ask(service, "e o Kala KA-C?", "Kala KA-C")
    assert shelby.product_id == 119
    assert kala.product_id == 120
    shelby_values = canonical(shelby.facts)
    kala_values = canonical(kala.facts)
    assert (shelby_values["preço"], shelby_values["parcelamento máximo sem juros"]) == (
        "R$ 159,90",
        "3x",
    )
    assert shelby_values["valor da parcela"] == "R$ 53,30"
    assert (kala_values["preço"], kala_values["parcelamento máximo sem juros"]) == (
        "R$ 349,90",
        "4x",
    )
    assert kala_values["valor da parcela"] == "R$ 87,48"


def test_money_facts_are_decimal_half_up(service: CatalogService) -> None:
    _, kala = _ask(service, "quanto sai o Kala KA-C?", "Kala KA-C")
    _, kalani = _ask(service, "quanto sai o Kalani KAL-700T?", "Kalani KAL-700T")
    for item in (kala, kalani):
        for fact in item.facts:
            if fact.kind in {FactKind.PRICE, FactKind.PERCENT}:
                assert type(fact.value) is Decimal
    kala_installment = next(f for f in kala.facts if f.label == "valor da parcela")
    assert (kala_installment.value, kala_installment.canonical) == (Decimal("87.48"), "R$ 87,48")
    values = canonical(kalani.facts)
    assert (values["preço promocional"], values["parcelamento máximo sem juros"]) == (
        "R$ 323,10",
        "4x",
    )
    kalani_installment = next(f for f in kalani.facts if f.label == "valor da parcela")
    assert kalani_installment.value == Decimal("80.78")
    assert kalani_installment.canonical == "R$ 80,78"


def test_ohana_promotion_replaces_the_pix(service: CatalogService) -> None:
    _, item = _ask(service, "quanto custa o Ohana CK-20?", "Ohana CK-20")
    values = canonical(item.facts)
    assert item.product_id == 121
    assert values["preço original"] == "R$ 549,00"
    assert values["desconto da promoção"] == "20%"
    assert values["preço promocional"] == "R$ 439,20"
    assert (values["parcelamento máximo sem juros"], values["valor da parcela"]) == (
        "5x",
        "R$ 87,84",
    )
    assert "preço no PIX" not in values
    assert "desconto do PIX" not in values
    assert "R$ 417,24" not in values.values()
    assert "R$ 521,55" not in values.values()


@pytest.mark.parametrize(
    ("name", "product_id", "percent", "promotional"),
    [
        ("Kalani KAL-700T", 127, "10%", "R$ 323,10"),
        ("Crafter HT-100", 90, "18%", "R$ 1.967,18"),
        ("Taylor 110e", 94, "8%", "R$ 5.519,08"),
    ],
)
def test_active_promotions_replace_the_pix(
    service: CatalogService, name: str, product_id: int, percent: str, promotional: str
) -> None:
    _, item = _ask(service, f"quanto custa o {name}?", name)
    values = canonical(item.facts)
    assert item.product_id == product_id
    assert (values["desconto da promoção"], values["preço promocional"]) == (percent, promotional)
    assert "preço no PIX" not in values


def test_promotion_dropped_when_product_is_unavailable(data_copy: Path) -> None:
    # Promotion 12 (product 127) stays active in the copy; only the stock goes to 0.
    set_cell(data_copy, "products", "product_id", 127, "stock_quantity", "0")
    service = CatalogService(load_data_store(data_copy), UnusedIndex())  # type: ignore[arg-type]
    _, item = _ask(service, "quanto custa o Kalani KAL-700T?", "Kalani KAL-700T")
    values = canonical(item.facts)
    assert (item.product_id, item.availability) == (127, Availability.OUT_OF_STOCK)
    assert values["disponibilidade"] == "temporariamente indisponível"
    assert not {"preço original", "desconto da promoção", "preço promocional"} & set(values)
    assert "10%" not in values.values()
    assert "R$ 323,10" not in values.values()


def test_inactive_promotion_mentioned(service: CatalogService) -> None:
    _, item = _ask(service, "e a promoção de Páscoa do Martin D-28?", "Martin D-28")
    values = canonical(item.facts)
    assert item.product_id == 93
    assert values["promoção citada"] == "não está ativa no momento"
    assert (values["preço"], values["preço no PIX"]) == ("R$ 11.499,00", "R$ 10.924,05")
    assert not {"preço original", "desconto da promoção", "preço promocional"} & set(values)
    assert not {"15%", "10%"} & set(values.values())
    for fact in item.facts:
        for forbidden in ("já passou", "voltar", "volta", "em breve"):
            assert forbidden not in fact.canonical


def test_no_promotion_fact_without_mention(service: CatalogService) -> None:
    _, item = _ask(service, "quanto custa o Takamine GD20?", "Takamine GD20")
    assert "promoção citada" not in labels(item.facts)


def test_quantity_above_stock_is_not_guaranteed(service: CatalogService) -> None:
    answer, item = _ask(service, "quero 3 unidades do Martin D-28", "Martin D-28")
    values = canonical(item.facts)
    assert item.product_id == 93
    assert values["quantidade pedida"] == "quantidade não garantida"
    assert answer.offer_handoff is True
    assert not carries_count(answer.facts, int(raw_product(93)["stock_quantity"]))
    assert values["disponibilidade"] == "disponível no momento"


def test_quantity_within_stock_has_no_fact(service: CatalogService) -> None:
    answer, item = _ask(service, "quero 2 unidades do Martin D-28", "Martin D-28")
    assert "quantidade pedida" not in labels(item.facts)
    assert answer.offer_handoff is False


@pytest.mark.parametrize(
    ("message", "name", "product_id", "availability", "phrase"),
    [
        (
            "Tem o Giannini GF-3D?",
            "Giannini GF-3D",
            96,
            Availability.OUT_OF_STOCK,
            "temporariamente indisponível",
        ),
        (
            "tem o Shelby SN-7C?",
            "Shelby SN-7C",
            113,
            Availability.DISCONTINUED,
            "não faz mais parte do catálogo",
        ),
        (
            "tem o Ibanez Bass 2X?",
            "Ibanez Bass 2X",
            136,
            Availability.DISCONTINUED,
            "não faz mais parte do catálogo",
        ),
        (
            "tem o Kala KA-ABP-CTG?",
            "Kala KA-ABP-CTG",
            130,
            Availability.COMING_SOON,
            "ainda não está disponível para venda",
        ),
    ],
)
def test_unavailable_products_are_never_available(
    service: CatalogService,
    message: str,
    name: str,
    product_id: int,
    availability: Availability,
    phrase: str,
) -> None:
    _, item = _ask(service, message, name)
    values = canonical(item.facts)
    assert (item.product_id, item.availability) == (product_id, availability)
    assert values["disponibilidade"] == phrase
    assert "disponível no momento" not in values.values()
    assert not PRICE_LABELS & set(values)
    # 136 has 13 in stock and 130 has 2: the count never reaches a fact (Regra 3).
    assert not carries_count(item.facts, int(raw_product(product_id)["stock_quantity"]))


def test_quantity_of_an_unavailable_product_has_no_fact(service: CatalogService) -> None:
    answer, item = _ask(service, "quero 20 unidades do Ibanez Bass 2X", "Ibanez Bass 2X")
    assert "quantidade pedida" not in labels(item.facts)
    assert not carries_count(answer.facts, 13)


@pytest.mark.parametrize("price", [1000.0, Decimal("0"), Decimal("-1"), Decimal("NaN")])
def test_request_rejects_float_and_non_positive_price(price: object) -> None:
    expected = TypeError if isinstance(price, float) else ValueError
    with pytest.raises(expected):
        CatalogRequest("quais violões até mil?", max_price=price)  # type: ignore[arg-type]


def test_request_trims_and_drops_blank_entities() -> None:
    request = CatalogRequest("oi", product="  Takamine GD20 ", category="   ")
    assert (request.product, request.category) == ("Takamine GD20", None)
    assert CatalogRequest("oi", max_price=Decimal("1000")).max_price == Decimal("1000")


def test_answer_logs_the_outcome_not_the_message(
    service: CatalogService, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG, logger="sustenido_sdr.catalog"):
        service.answer(CatalogRequest("quero 3 unidades do Martin D-28", product="Martin D-28"))
    assert "product" in caplog.text
    assert "93" in caplog.text
    for private in ("Martin", "unidades", "quero"):
        assert private not in caplog.text
