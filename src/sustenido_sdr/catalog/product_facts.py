"""Facts of a product, in two formats (zona vermelha; Regras 1, 3, 4 e 5; F06 spec §6).

- Summary (roles `alternative`, `nearest`, `candidate`, `listed`, `promoted`): name, category,
  availability and, when `available`, the table price or the promotion trio.
- Detail (roles `requested`, `suggested`): the summary plus, when `available`, the PIX price and
  discount (only without a promotion) and the installments, then the specs in Portuguese.

The availability comes from F02 (`Product.availability`), and a promotion is applied only to an
`available` product, without the PIX on top. No fact carries the stock quantity or derives from
it (Regra 3); the stock is only compared with the quantity asked, in `catalog.service`.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from decimal import Decimal
from types import MappingProxyType
from typing import Any

from sustenido_sdr.catalog.pricing import (
    PIX_DISCOUNT_PERCENT,
    installment_plan,
    pix_price,
    promotional_price,
)
from sustenido_sdr.data.models import Availability, Category, Product, Promotion
from sustenido_sdr.data.store import record_source
from sustenido_sdr.facts import Fact, FactKind

# The PIX discount is a rule of the manual (section 3), not a column of the CSVs.
PIX_SOURCE = "manual §3"

AVAILABILITY_PHRASES: Mapping[Availability, str] = MappingProxyType(
    {
        Availability.AVAILABLE: "disponível no momento",
        Availability.OUT_OF_STOCK: "temporariamente indisponível",
        Availability.DISCONTINUED: "não faz mais parte do catálogo",
        Availability.COMING_SOON: "ainda não está disponível para venda",
    }
)
# Never "já passou" nor a promise of return: an inactive promotion may be a future one (Regra 5).
INACTIVE_PROMOTION_PHRASE = "não está ativa no momento"
QUANTITY_NOT_GUARANTEED_PHRASE = "quantidade não garantida"
# Never a promise of restocking (PRD §6 F06).
EMPTY_CATEGORY_PHRASE = "categoria sem produtos"

# Spec keys of the data and their labels; any other key keeps its own name.
SPEC_LABELS: Mapping[str, str] = MappingProxyType(
    {
        "top": "tampo",
        "back_sides": "fundo e laterais",
        "neck": "braço",
        "strings": "cordas",
        "scale": "escala",
        "electronics": "eletroacústico",
        "color": "cor",
        "body": "corpo",
        "shells": "cascos",
        "pieces": "peças",
        "hardware": "ferragens",
        "keys": "teclas",
        "type": "tipo",
        "polyphony": "polifonia",
    }
)
# Only the closed vocabulary is translated; woods, colors and sizes stay as in the CSV.
SPEC_VALUES: Mapping[str, str] = MappingProxyType(
    {
        "steel": "aço",
        "nylon": "nylon",
        "yes": "sim",
        "no": "não",
        "included": "incluídas",
        "Synthesizer": "sintetizador",
    }
)


def availability_phrase(availability: Availability) -> str:
    """What the customer may be told about the availability (PRD §6 F06)."""
    return AVAILABILITY_PHRASES[availability]


def applied_promotion(product: Product, promotion: Promotion | None) -> Promotion | None:
    """The promotion shown with the product: an active one, on an `available` product only.

    A product that stops being available loses the promotion in the answer (Regra 5).
    """
    if promotion is None or not promotion.is_active:
        return None
    if product.availability is not Availability.AVAILABLE:
        return None
    return promotion


def spec_pairs(specs: Mapping[str, str]) -> tuple[tuple[str, str], ...]:
    """The specs as `(label, value)` in Portuguese, in the CSV order; blank ones are skipped."""
    pairs = []
    for key, value in specs.items():
        label = SPEC_LABELS.get(key, key)
        shown = SPEC_VALUES.get(value, value)
        if label.strip() and shown.strip():
            pairs.append((label, shown))
    return tuple(pairs)


def _fact(kind: FactKind, label: str, value: Any, source: str) -> Fact:
    # `Any`: the value type depends on the kind, and `Fact` checks it per kind.
    return Fact(kind=kind, label=label, value=value, source=source)


def _product_source(product: Product) -> str:
    return record_source("products", product.product_id)


def _summary(product: Product, applied: Promotion | None) -> Iterator[Fact]:
    source = _product_source(product)
    yield _fact(FactKind.NAME, "produto", product.name, source)
    if product.category_name is not None:
        category_source = record_source("categories", product.category_id)
        yield _fact(FactKind.NAME, "categoria", product.category_name, category_source)
    phrase = availability_phrase(product.availability)
    yield _fact(FactKind.STOCK, "disponibilidade", phrase, source)
    if product.availability is not Availability.AVAILABLE:
        return
    if applied is None:
        yield _fact(FactKind.PRICE, "preço", product.price, source)
        return
    promotion_source = record_source("promotions", applied.promotion_id)
    promotional = promotional_price(product.price, applied.discount_percent)
    yield _fact(FactKind.PRICE, "preço original", product.price, source)
    yield _fact(
        FactKind.PERCENT, "desconto da promoção", applied.discount_percent, promotion_source
    )
    yield _fact(FactKind.PRICE, "preço promocional", promotional, promotion_source)


def _payment(product: Product, applied: Promotion | None) -> Iterator[Fact]:
    """PIX (without a promotion) and installments, on the promotional price when there is one."""
    base: Decimal
    if applied is None:
        base, base_source = product.price, _product_source(product)
        yield _fact(FactKind.PRICE, "preço no PIX", pix_price(product.price), base_source)
        yield _fact(FactKind.PERCENT, "desconto do PIX", PIX_DISCOUNT_PERCENT, PIX_SOURCE)
    else:
        base = promotional_price(product.price, applied.discount_percent)
        base_source = record_source("promotions", applied.promotion_id)
    plan = installment_plan(base)
    if plan is not None:
        yield _fact(FactKind.INSTALLMENTS, "parcelamento máximo sem juros", plan.count, base_source)
        yield _fact(FactKind.PRICE, "valor da parcela", plan.amount, base_source)


def summary_facts(product: Product, promotion: Promotion | None) -> tuple[Fact, ...]:
    """The summary format; `promotion` is the store's promotion in force, applied if allowed."""
    return tuple(_summary(product, applied_promotion(product, promotion)))


def detail_facts(product: Product, promotion: Promotion | None) -> tuple[Fact, ...]:
    """The detail format: the summary, the payment facts when `available`, then the specs."""
    applied = applied_promotion(product, promotion)
    facts = list(_summary(product, applied))
    if product.availability is Availability.AVAILABLE:
        facts.extend(_payment(product, applied))
    source = _product_source(product)
    facts.extend(
        _fact(FactKind.NAME, label, value, source) for label, value in spec_pairs(product.specs)
    )
    return tuple(facts)


def inactive_promotion_fact(product: Product) -> Fact:
    """The customer cited a promotion and none is applied (PRD §6 F06; Regra 5)."""
    return _fact(
        FactKind.PROMOTION, "promoção citada", INACTIVE_PROMOTION_PHRASE, _product_source(product)
    )


def quantity_not_guaranteed_fact(product: Product) -> Fact:
    """More units asked than in stock: the only stock-related fact, and it shows no count."""
    return _fact(
        FactKind.STOCK,
        "quantidade pedida",
        QUANTITY_NOT_GUARANTEED_PHRASE,
        _product_source(product),
    )


def empty_category_facts(category: Category) -> tuple[Fact, Fact]:
    """A category that exists without products: its name and `categoria sem produtos`."""
    source = record_source("categories", category.category_id)
    return (
        _fact(FactKind.NAME, "categoria", category.name, source),
        _fact(FactKind.STOCK, "situação da categoria", EMPTY_CATEGORY_PHRASE, source),
    )
