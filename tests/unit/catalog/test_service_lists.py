"""Name, category, listings and active promotions (SVC-NAME-*, SVC-EMPTY-CATEGORY-01,
SVC-LISTING-*, SVC-PROMOTIONS-LIST-01).

Oracle: the raw CSVs (availability = `active` with stock > 0, Regra 3) and the PRD numbers.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

from sustenido_sdr.catalog.models import CatalogAnswer, CatalogOutcome, CatalogRequest, ItemRole
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.data.models import Availability
from sustenido_sdr.data.store import load_data_store
from tests.unit.catalog.helpers import UnusedIndex, canonical, labels, percent_facts
from tests.unit.data.helpers import raw_rows, set_cell

CAMPAIGNS = (
    "Aniversário da Loja",
    "Black Friday",
    "Volta às Aulas",
    "Queima de Estoque",
    "Semana do Músico",
)


def _available_ids(
    *, category: int | None, max_price: str | None, strings: str | None
) -> list[int]:
    """Available products by table price and id, straight from the raw CSV."""
    selected = []
    for row in raw_rows("products"):
        specs = json.loads(row["specs"])
        if row["status"] != "active" or int(row["stock_quantity"]) <= 0:
            continue
        if category is not None and int(row["category_id"]) != category:
            continue
        if max_price is not None and Decimal(row["price_brl"]) > Decimal(max_price):
            continue
        if strings is not None and specs.get("strings", strings) != strings:
            continue
        selected.append((Decimal(row["price_brl"]), int(row["product_id"])))
    return [product_id for _, product_id in sorted(selected)]


def _listing(
    service: CatalogService, message: str, category: str | None, max_price: str | None
) -> CatalogAnswer:
    price = None if max_price is None else Decimal(max_price)
    answer = service.answer(CatalogRequest(message, category=category, max_price=price))
    assert answer.outcome is CatalogOutcome.LISTING
    assert all(item.role is ItemRole.LISTED for item in answer.items)
    assert all(item.availability is Availability.AVAILABLE for item in answer.items)
    return answer


def test_ambiguous_name_lists_five_of_ten(service: CatalogService) -> None:
    answer = service.answer(CatalogRequest("quanto custa o Yamaha?", product="Yamaha"))
    assert answer.outcome is CatalogOutcome.AMBIGUOUS
    assert [item.product_id for item in answer.items] == [81, 87, 82, 92, 114]
    assert all(item.role is ItemRole.CANDIDATE for item in answer.items)
    assert (answer.total, answer.remaining) == (10, 5)
    found = set(labels(answer.facts))
    assert "preço no PIX" not in found
    assert "parcelamento máximo sem juros" not in found


def test_unknown_product_is_not_found(service: CatalogService) -> None:
    answer = service.answer(
        CatalogRequest("quanto custa o Steinway Modelo D?", product="Steinway Modelo D")
    )
    assert answer.outcome is CatalogOutcome.NOT_FOUND
    assert (answer.items, answer.facts) == ((), ())
    assert (answer.total, answer.remaining, answer.offer_handoff) == (None, None, False)


def test_empty_categories_by_category_and_by_product(service: CatalogService) -> None:
    requests = [
        CatalogRequest("vocês têm violino?", category="violino"),
        CatalogRequest("tem instrumento de sopro?", category="sopros"),
        CatalogRequest("tem violino?", product="violino"),
    ]
    expected = [
        ["Cordas Orquestrais"],
        ["Instrumentos de Sopro (Madeiras)", "Instrumentos de Sopro (Metais)"],
        ["Cordas Orquestrais"],
    ]
    for request, names in zip(requests, expected, strict=True):
        answer = service.answer(request)
        assert answer.outcome is CatalogOutcome.EMPTY_CATEGORY
        assert answer.items == ()
        pairs = [
            (answer.facts[i].label, answer.facts[i].value, answer.facts[i + 1].value)
            for i in range(0, len(answer.facts), 2)
        ]
        assert pairs == [("categoria", name, "categoria sem produtos") for name in names]
        assert all(fact.label in {"categoria", "situação da categoria"} for fact in answer.facts)
        for fact in answer.facts:
            for promise in ("reposição", "em breve", "vai chegar"):
                assert promise not in fact.canonical
    sources = [fact.source for fact in service.answer(requests[1]).facts]
    assert sources == [
        "categories.csv:6",
        "categories.csv:6",
        "categories.csv:7",
        "categories.csv:7",
    ]


def test_unknown_category_is_not_found(service: CatalogService) -> None:
    answer = service.answer(CatalogRequest("tem acordeão?", category="acordeão"))
    assert answer.outcome is CatalogOutcome.NOT_FOUND
    assert (answer.items, answer.facts, answer.total) == ((), (), None)


def test_listing_violoes_up_to_1000(service: CatalogService) -> None:
    answer = _listing(service, "Quais violões disponíveis até R$ 1.000?", "violões", "1000")
    oracle = _available_ids(category=5, max_price="1000", strings=None)
    assert oracle[:5] == [83, 85, 89, 88, 81]
    assert [item.product_id for item in answer.items] == oracle[:5]
    assert (answer.total, answer.remaining) == (len(oracle), len(oracle) - 5) == (12, 7)
    assert [canonical(item.facts)["preço"] for item in answer.items] == [
        "R$ 429,90",
        "R$ 459,90",
        "R$ 549,00",
        "R$ 579,90",
        "R$ 599,90",
    ]
    assert all(
        canonical(item.facts)["disponibilidade"] == "disponível no momento" for item in answer.items
    )


def test_listing_refined_by_type(service: CatalogService) -> None:
    nylon = _listing(service, "e de nylon?", "violão de nylon", "1000")
    assert [item.product_id for item in nylon.items] == [83, 85, 81, 84, 82]
    assert [item.product_id for item in nylon.items] == _available_ids(
        category=5, max_price="1000", strings="nylon"
    )
    assert (nylon.total, nylon.remaining) == (5, 0)
    steel = _listing(service, "e de aço?", "violões", "1000")
    steel_oracle = _available_ids(category=5, max_price="1000", strings="steel")
    assert [item.product_id for item in steel.items] == steel_oracle[:5]
    assert (steel.total, steel.remaining) == (7, 2)
    electric = _listing(service, "e elétrico?", "violões", "1000")
    assert [item.product_id for item in electric.items] == [107]
    assert (electric.total, electric.remaining) == (1, 0)


def test_type_qualifier_without_category(service: CatalogService) -> None:
    answer = _listing(service, "tem de nylon?", "nylon", None)
    # A product without the `strings` spec (keyboards, drums) passes the type filter.
    oracle = _available_ids(category=None, max_price=None, strings="nylon")
    assert [item.product_id for item in answer.items] == oracle[:5]
    assert (answer.total, answer.remaining) == (len(oracle), len(oracle) - 5)


def test_active_promotions_list(service: CatalogService) -> None:
    answer = service.answer(CatalogRequest("Tem promoção?"))
    assert answer.outcome is CatalogOutcome.PROMOTIONS
    assert [item.product_id for item in answer.items] == [127, 121, 90, 94]
    assert all(item.role is ItemRole.PROMOTED for item in answer.items)
    assert (answer.total, answer.remaining) == (4, 0)
    trios = [
        tuple(
            canonical(item.facts)[label]
            for label in ("preço original", "desconto da promoção", "preço promocional")
        )
        for item in answer.items
    ]
    assert trios == [
        ("R$ 359,00", "10%", "R$ 323,10"),
        ("R$ 549,00", "20%", "R$ 439,20"),
        ("R$ 2.399,00", "18%", "R$ 1.967,18"),
        ("R$ 5.999,00", "8%", "R$ 5.519,08"),
    ]
    # With a category in the request, still the whole list (F06 spec §3, Suposição 22).
    with_category = service.answer(CatalogRequest("tem promoção de violão?", category="violão"))
    assert [item.product_id for item in with_category.items] == [127, 121, 90, 94]


def test_promotions_list_has_no_campaign_percent(service: CatalogService) -> None:
    answer = service.answer(CatalogRequest("Tem promoção?"))
    assert [fact.canonical for fact in percent_facts(answer.facts)] == ["10%", "20%", "18%", "8%"]
    for item in answer.items:
        assert len(percent_facts(item.facts)) == 1
    for fact in answer.facts:
        for campaign in CAMPAIGNS:
            assert campaign not in fact.canonical


def test_promotions_list_skips_unavailable_products(data_copy: Path) -> None:
    set_cell(data_copy, "products", "product_id", 127, "stock_quantity", "0")
    service = CatalogService(load_data_store(data_copy), UnusedIndex())  # type: ignore[arg-type]
    answer = service.answer(CatalogRequest("tem desconto?"))
    assert [item.product_id for item in answer.items] == [121, 90, 94]
    assert (answer.total, answer.remaining) == (3, 0)
    assert "R$ 323,10" not in [fact.canonical for fact in answer.facts]
