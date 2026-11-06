"""Alternatives for an unavailable product (SVC-AVAILABILITY-*, SVC-ALTERNATIVES-*).

Zona vermelha (Regra 3): an alternative is always `available`, and no fact shows a stock count.
Oracle: the PRD and contract numbers, checked against the raw CSVs; the edge cases use synthetic
products, so they need no CSV (F06 spec §3, Alternativas).
"""

from __future__ import annotations

import json
from decimal import Decimal
from types import MappingProxyType

import pytest

from sustenido_sdr.catalog.alternatives import (
    ALTERNATIVE_PRICE_RANGE,
    ALTERNATIVES_MAX_ITEMS,
    select_alternatives,
)
from sustenido_sdr.catalog.models import CatalogAnswer, CatalogOutcome, CatalogRequest, ItemRole
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.models import Availability, Product, ProductStatus
from tests.unit.catalog.helpers import canonical, carries_count, raw_available, raw_product

CATEGORY_ID = 5


def _ask(service: CatalogService, name: str) -> CatalogAnswer:
    answer = service.answer(CatalogRequest(f"tem o {name}?", product=name))
    assert answer.outcome is CatalogOutcome.PRODUCT
    return answer


def _ids(answer: CatalogAnswer, role: ItemRole) -> list[int]:
    return [item.product_id for item in answer.items if item.role is role]


def _strings(product_id: int) -> str | None:
    return json.loads(raw_product(product_id)["specs"]).get("strings")


def test_out_of_stock_alternatives(service: CatalogService) -> None:
    answer = _ask(service, "Giannini GF-3D")
    assert [(item.product_id, item.role) for item in answer.items] == [
        (96, ItemRole.REQUESTED),
        (107, ItemRole.ALTERNATIVE),
        (86, ItemRole.ALTERNATIVE),
        (91, ItemRole.ALTERNATIVE),
    ]
    requested, *alternatives = answer.items
    assert requested.availability is Availability.OUT_OF_STOCK
    for item, price in zip(alternatives, ["R$ 799,00", "R$ 749,00", "R$ 899,00"], strict=True):
        values = canonical(item.facts)
        assert item.availability is Availability.AVAILABLE
        assert values["disponibilidade"] == "disponível no momento"
        assert values["categoria"] == "Violões"
        assert values["preço"] == price
    assert answer.offer_handoff is False
    # The answer keeps its facts grouped by item, in the order of the items.
    assert answer.facts == tuple(fact for item in answer.items for fact in item.facts)


def test_discontinued_nylon_alternatives(service: CatalogService) -> None:
    answer = _ask(service, "Shelby SN-7C")
    assert _ids(answer, ItemRole.ALTERNATIVE) == [84, 82, 81]
    assert _strings(113) == "nylon"
    assert [_strings(i) for i in _ids(answer, ItemRole.ALTERNATIVE)] == ["nylon"] * 3
    prices = [canonical(item.facts)["preço"] for item in answer.items[1:]]
    assert prices == ["R$ 689,00", "R$ 849,00", "R$ 599,90"]
    assert answer.offer_handoff is False


def test_coming_soon_tie_broken_by_lower_price(service: CatalogService) -> None:
    answer = _ask(service, "Kala KA-ABP-CTG")
    assert _ids(answer, ItemRole.ALTERNATIVE) == [126, 129, 125]
    alternatives = answer.items[1:]
    assert all(canonical(item.facts)["categoria"] == "Ukuleles" for item in alternatives)
    assert all(item.availability is Availability.AVAILABLE for item in alternatives)
    # 126 (R$ 1.599,00) and 129 (R$ 1.899,00) are both R$ 150,00 from the R$ 1.749,00 of 130.
    assert canonical(alternatives[0].facts)["preço"] == "R$ 1.599,00"
    assert canonical(alternatives[1].facts)["preço"] == "R$ 1.899,00"


def test_no_alternative_within_range_offers_the_nearest(service: CatalogService) -> None:
    answer = _ask(service, "Ibanez Bass 2X")
    assert [(item.product_id, item.role) for item in answer.items] == [
        (136, ItemRole.REQUESTED),
        (138, ItemRole.NEAREST),
    ]
    nearest = answer.items[1]
    values = canonical(nearest.facts)
    assert nearest.availability is Availability.AVAILABLE
    assert values["produto"] == "Music Man Bass 4X Electric Bass"
    assert values["preço"] == "R$ 7.157,00"
    assert answer.offer_handoff is True


@pytest.mark.parametrize(
    ("name", "reference_id"),
    [
        ("Giannini GF-3D", 96),
        ("Shelby SN-7C", 113),
        ("Ibanez Bass 2X", 136),
        ("Kala KA-ABP-CTG", 130),
    ],
)
def test_suggestions_are_available_and_hide_the_stock(
    service: CatalogService, name: str, reference_id: int
) -> None:
    answer = _ask(service, name)
    first, *suggestions = answer.items
    assert first.product_id == reference_id
    assert suggestions
    for item in suggestions:
        assert item.availability is Availability.AVAILABLE
        assert raw_available(item.product_id)
        assert (
            raw_product(item.product_id)["category_id"] == raw_product(reference_id)["category_id"]
        )
    for item in answer.items:
        assert not carries_count(item.facts, int(raw_product(item.product_id)["stock_quantity"]))


def test_available_product_gets_no_alternative(service: CatalogService) -> None:
    answer = _ask(service, "Takamine GD20")
    assert [item.role for item in answer.items] == [ItemRole.REQUESTED]
    assert answer.offer_handoff is False


# --- Edge cases with synthetic products (no CSV) ---


def _product(
    product_id: int,
    price: str,
    *,
    strings: str | None = None,
    availability: Availability = Availability.AVAILABLE,
) -> Product:
    available = availability is Availability.AVAILABLE
    return Product(
        product_id=product_id,
        name=f"Synthetic {product_id}",
        category_id=CATEGORY_ID,
        category_name="Synthetic category",
        description="",
        specs=MappingProxyType({} if strings is None else {"strings": strings}),
        price=Decimal(price),
        status=ProductStatus.ACTIVE if available else ProductStatus.DISCONTINUED,
        stock_quantity=5 if available else 0,
        availability=availability,
    )


def _ids_of(products: tuple[Product, ...]) -> list[int]:
    return [product.product_id for product in products]


def test_constants_follow_the_spec() -> None:
    assert ALTERNATIVES_MAX_ITEMS == 3
    assert Decimal("0.30") == ALTERNATIVE_PRICE_RANGE


@pytest.mark.parametrize(
    ("reference_price", "inside", "outside"),
    [
        # The spec's own numbers for product 136: R$ 308,70 to R$ 573,30.
        ("441.00", "308.70", "308.69"),
        ("441.00", "573.30", "573.31"),
        # Prices where float arithmetic would put the exact 70% (91,21) or 130% (132,08) out.
        ("130.30", "91.21", "91.20"),
        ("101.60", "132.08", "132.09"),
    ],
)
def test_range_limits_are_inclusive(reference_price: str, inside: str, outside: str) -> None:
    reference = _product(1, reference_price, availability=Availability.DISCONTINUED)
    selection = select_alternatives(reference, [_product(10, inside), _product(11, outside)])
    assert _ids_of(selection.alternatives) == [10]
    assert selection.nearest is None
    assert selection.offer_handoff is False


def test_same_strings_come_before_closer_prices_and_the_cut_is_three() -> None:
    reference = _product(1, "1000.00", strings="nylon", availability=Availability.OUT_OF_STOCK)
    pool = [
        _product(30, "1250.00", strings="nylon"),
        _product(31, "1200.00", strings="nylon"),
        _product(32, "1010.00", strings="steel"),
        _product(33, "800.00", strings="nylon"),
        _product(34, "1000.00", strings="steel"),
    ]
    selection = select_alternatives(reference, pool)
    # The three nylon ones first (R$ 200,00 apart: the lower price wins, then R$ 250,00), and the
    # closer steel ones are cut by the limit of three.
    assert _ids_of(selection.alternatives) == [33, 31, 30]
    assert selection.nearest is None


def test_reference_without_strings_has_no_preference() -> None:
    reference = _product(1, "1000.00", availability=Availability.DISCONTINUED)
    pool = [
        _product(20, "1100.00", strings="steel"),
        _product(21, "1010.00", strings="nylon"),
        _product(22, "900.00"),
    ]
    selection = select_alternatives(reference, pool)
    # By price difference only: 21 (R$ 10,00), then 22 and 20 (R$ 100,00 each, lower price first).
    assert _ids_of(selection.alternatives) == [21, 22, 20]


def test_ties_break_by_lower_price_then_lower_id() -> None:
    reference = _product(1, "1000.00", availability=Availability.DISCONTINUED)
    pool = [_product(42, "1100.00"), _product(41, "900.00"), _product(40, "900.00")]
    selection = select_alternatives(reference, pool)
    assert _ids_of(selection.alternatives) == [40, 41, 42]


def test_nearest_when_nothing_is_in_range() -> None:
    reference = _product(1, "1000.00", availability=Availability.DISCONTINUED)
    # Out of range: 1500 and 500 are both R$ 500,00 away (the lower price wins), 100 is the
    # cheapest but farther (R$ 900,00), and 3000 is the farthest.
    pool = [
        _product(52, "1500.00"),
        _product(53, "500.00"),
        _product(54, "100.00"),
        _product(50, "3000.00"),
    ]
    selection = select_alternatives(reference, pool)
    assert selection.alternatives == ()
    assert selection.nearest is not None
    assert selection.nearest.product_id == 53
    assert selection.offer_handoff is True


def test_nearest_tie_on_price_and_difference_goes_to_the_lower_id() -> None:
    reference = _product(1, "1000.00", availability=Availability.DISCONTINUED)
    selection = select_alternatives(reference, [_product(61, "2000.00"), _product(60, "2000.00")])
    assert selection.nearest is not None
    assert selection.nearest.product_id == 60


def test_empty_pool_offers_handoff_only() -> None:
    reference = _product(1, "1000.00", availability=Availability.DISCONTINUED)
    selection = select_alternatives(reference, [])
    assert selection.alternatives == ()
    assert selection.nearest is None
    assert selection.offer_handoff is True


def test_pool_members_that_are_not_available_or_are_the_reference_are_ignored() -> None:
    reference = _product(1, "1000.00", availability=Availability.OUT_OF_STOCK)
    unavailable = [
        _product(70, "1000.00", availability=Availability.OUT_OF_STOCK),
        _product(71, "1001.00", availability=Availability.DISCONTINUED),
        _product(72, "1002.00", availability=Availability.COMING_SOON),
        reference,
    ]
    only_unavailable = select_alternatives(reference, unavailable)
    assert only_unavailable.alternatives == ()
    assert only_unavailable.nearest is None
    assert only_unavailable.offer_handoff is True
    mixed = select_alternatives(reference, [*unavailable, _product(73, "1300.00")])
    assert _ids_of(mixed.alternatives) == [73]
