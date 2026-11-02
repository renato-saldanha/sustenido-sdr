"""Shipping rules of the F08 (spec §3, §6): destination region, fee and no quote elsewhere.

Contract items SVC-SHIPPING-01 and SVC-SHIPPING-02. Expected values are written by hand from the
manual (§5.1, §5.2) and the PRD (§6 F08).
"""

from __future__ import annotations

import re
from decimal import Decimal

import pytest

from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.store_info import ShippingInfo, ShippingRegion, StoreInfo, StoreInfoTopic
from sustenido_sdr.store_info.shipping import resolve_region
from tests.unit.store_info.conftest import facts_from, has_all

# The table of the spec (§6, "Região do frete"), written by hand.
REGION_EXAMPLES = [
    ("Tem frete grátis para Dourados?", ShippingRegion.OTHER_CITY),
    ("qual o frete pra Campo Grande?", ShippingRegion.METRO),
    ("vocês entregam em campo grande?", ShippingRegion.METRO),
    ("como funciona o frete?", ShippingRegion.UNKNOWN),
    ("frete pra dourados", ShippingRegion.UNKNOWN),
    ("o frete é grátis fora de Campo Grande?", ShippingRegion.UNKNOWN),
    ("entregam em Dourados e em Campo Grande?", ShippingRegion.UNKNOWN),
]


def _prices(answer_facts: tuple[Fact, ...]) -> list[str]:
    return [fact.canonical for fact in answer_facts if fact.kind is FactKind.PRICE]


@pytest.mark.parametrize(
    ("total", "fee", "free", "prices"),
    [
        ("450.00", Decimal("35.00"), False, ["R$ 450,00", "R$ 35,00"]),
        ("500.00", Decimal("35.00"), False, ["R$ 500,00", "R$ 35,00"]),
        ("600.00", None, True, ["R$ 600,00"]),
    ],
)
def test_metro_fee_by_order_total(
    service: StoreInfo, total: str, fee: Decimal | None, free: bool, prices: list[str]
) -> None:
    answer = service.answer(
        "quanto é o frete?",
        StoreInfoTopic.SHIPPING,
        order_total=Decimal(total),
        destination="Campo Grande",
    )
    assert answer.shipping == ShippingInfo(
        region=ShippingRegion.METRO, order_total=Decimal(total), fee=fee, free_shipping=free
    )
    assert _prices(answer.facts) == prices
    deadlines = [fact.canonical for fact in answer.facts if fact.kind is FactKind.DEADLINE]
    assert deadlines == ["1 a 3 dias úteis"]


@pytest.mark.parametrize(
    ("total", "cents", "free"),
    [("500.004", "500.00", False), ("500.005", "500.01", True)],
)
def test_order_total_rounds_half_up_to_cents(
    service: StoreInfo, total: str, cents: str, free: bool
) -> None:
    answer = service.answer(
        "quanto é o frete?",
        StoreInfoTopic.SHIPPING,
        order_total=Decimal(total),
        destination="Campo Grande",
    )
    assert answer.shipping is not None
    assert str(answer.shipping.order_total) == cents
    assert answer.shipping.free_shipping is free


def test_other_city_from_question_has_no_freight_value(service: StoreInfo) -> None:
    answer = service.answer("Tem frete grátis para Dourados?", StoreInfoTopic.SHIPPING)
    assert answer.shipping == ShippingInfo(
        region=ShippingRegion.OTHER_CITY, order_total=None, fee=None, free_shipping=None
    )
    carriers = (
        "PAC (Correios): prazo estimado de 5 a 12 dias úteis",
        "SEDEX (Correios): prazo estimado de 2 a 5 dias úteis",
        "Jadlog (.package): prazo estimado de 3 a 8 dias úteis",
        "calculado automaticamente com base no CEP de destino",
    )
    assert any(has_all(fact.canonical, carriers) for fact in facts_from(answer, "manual §5.2"))
    assert _prices(answer.facts) == []
    assert not any("R$ 35,00" in fact.canonical for fact in answer.facts)
    assert any(
        has_all(fact.canonical, ("acima de R$ 500,00", "só na região metropolitana de Campo"))
        for fact in answer.facts
    )
    assert answer.sections == ("5.1", "5.2", "5.3")


def test_other_city_never_gets_quote(service: StoreInfo) -> None:
    answer = service.answer(
        "quanto é o frete?",
        StoreInfoTopic.SHIPPING,
        order_total=Decimal("600.00"),
        destination="Dourados",
    )
    assert answer.shipping is not None
    assert answer.shipping.region is ShippingRegion.OTHER_CITY
    assert (answer.shipping.fee, answer.shipping.free_shipping) == (None, None)
    assert _prices(answer.facts) == []


@pytest.mark.parametrize(("question", "region"), REGION_EXAMPLES)
def test_region_rule_examples(question: str, region: ShippingRegion) -> None:
    assert resolve_region(question) is region


@pytest.mark.parametrize(
    ("question", "destination", "region"),
    [
        ("Tem frete grátis para Dourados?", "Campo Grande", ShippingRegion.METRO),
        ("qual o frete pra Campo Grande?", "Dourados", ShippingRegion.OTHER_CITY),
        ("qual o frete pra Campo Grande?", "   ", ShippingRegion.METRO),
    ],
)
def test_destination_comes_before_the_question(
    question: str, destination: str, region: ShippingRegion
) -> None:
    assert resolve_region(question, destination) is region


def test_unknown_region_has_both_rule_sets(service: StoreInfo) -> None:
    answer = service.answer("como funciona o frete?", StoreInfoTopic.SHIPPING)
    assert answer.shipping == ShippingInfo(
        region=ShippingRegion.UNKNOWN, order_total=None, fee=None, free_shipping=None
    )
    metro = [fact.canonical for fact in facts_from(answer, "manual §5.1")]
    assert any("taxa fixa de R$ 35,00" in text for text in metro)
    assert facts_from(answer, "manual §5.2")
    assert _prices(answer.facts) == []


def test_metro_region_drops_other_city_section(service: StoreInfo) -> None:
    answer = service.answer(
        "quanto é o frete?", StoreInfoTopic.SHIPPING, destination="Campo Grande"
    )
    assert facts_from(answer, "manual §5.2") == []
    assert answer.sections == ("5.1", "5.3")


@pytest.mark.parametrize("total", [450.0, Decimal("0"), Decimal("-1"), Decimal("NaN")])
def test_invalid_order_total_is_refused(service: StoreInfo, total: object) -> None:
    with pytest.raises(ValueError) as info:
        service.answer(
            "quanto é o frete?",
            StoreInfoTopic.SHIPPING,
            order_total=total,  # type: ignore[arg-type]
            destination="Campo Grande",
        )
    # A fixed message: no digit of the value in it.
    assert re.search(r"\d", str(info.value)) is None
