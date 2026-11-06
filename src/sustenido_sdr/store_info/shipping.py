"""Shipping for the F08 (spec §3, §6): destination region, facts by region, metropolitan fee.

The rule fails to the safe side: another city never gets a freight value (the store system prices
it by CEP, weight and size, PRD §6 F08), and an unknown region gets the rules of both regions, the
fee written as the metropolitan one. The order value is money: `Decimal`, half up (Regra 4).
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

from sustenido_sdr.facts import Fact, FactKind, format_brl
from sustenido_sdr.policies import PolicyManual
from sustenido_sdr.store_info.content import chunk_fact, make_fact, normalize
from sustenido_sdr.store_info.models import ShippingInfo, ShippingRegion

# Free only above it: an order of exactly R$ 500,00 pays the fee (PRD §6 F08; manual §5.1).
FREE_SHIPPING_ABOVE = Decimal("500.00")
METRO_SHIPPING_FEE = Decimal("35.00")
METRO_DELIVERY_DEADLINE = "1 a 3 dias úteis"
# The manual lists no municipality: in the pilot the region is the city itself (spec §3).
METRO_CITY = "campo grande"
# Carriers, not places: "pelo PAC" or "para o SEDEX" names no city.
IGNORED_PLACE_WORDS = ("PAC", "SEDEX", "Jadlog", "Correios")

METRO_SECTION = "5.1"
OTHER_CITIES_SECTION = "5.2"
SHIPPING_SECTIONS = (METRO_SECTION, OTHER_CITIES_SECTION)
INVALID_ORDER_TOTAL_MESSAGE = "order_total must be a finite Decimal greater than zero"
_CENT = Decimal("0.01")

_METRO_RULE_TEXT = (
    "Na região metropolitana de Campo Grande, um pedido de exatamente "
    f"{format_brl(FREE_SHIPPING_ABOVE)} paga a taxa fixa de {format_brl(METRO_SHIPPING_FEE)}; "
    f"o frete grátis vale para pedidos acima de {format_brl(FREE_SHIPPING_ABOVE)}."
)
_ORDER_BASE_TEXT = "O frete considera o valor final do pedido, já com as promoções aplicadas."
_FREE_ORDER_TEXT = (
    "Este pedido tem frete grátis na região metropolitana de Campo Grande, porque passa de "
    f"{format_brl(FREE_SHIPPING_ABOVE)}."
)
_METRO_ONLY_TEXT = (
    f"O frete grátis para pedidos acima de {format_brl(FREE_SHIPPING_ABOVE)} vale só na região "
    "metropolitana de Campo Grande."
)
_SPECIAL_FREIGHT_TEXT = (
    "Os baixos elétricos do catálogo seguem o frete padrão; o frete especial, com cotação "
    "individual, vale para instrumentos de grande porte: baterias acústicas, pianos digitais e "
    "contrabaixos."
)

# The prepositions of the rule on the normalized question ("até" has lost its accent there).
_METRO_MARK = re.compile(rf"\b(?:para|pra|pro|em|ate)\s+(?:[oa]\s+)?{re.escape(METRO_CITY)}\b")
# The same prepositions on the original question, where the case of the next word survives.
_WORD_AFTER_PREPOSITION = re.compile(
    r"\b(?:para|pra|pro|em|at[eé])\s+(?:[oa]\s+)?(\w+)", re.IGNORECASE
)
_STARTS_WITH_METRO_CITY = re.compile(rf"{re.escape(METRO_CITY)}\b")
_IGNORED_WORDS = frozenset(word.casefold() for word in IGNORED_PLACE_WORDS)


def _names_another_city(question: str) -> bool:
    """A capitalized word after a preposition of the rule that is not Campo Grande nor a carrier.

    A name typed in lowercase ("pra dourados") is not seen: the region stays unknown.
    """
    for match in _WORD_AFTER_PREPOSITION.finditer(question):
        word = match.group(1)
        if not word[0].isupper() or word.casefold() in _IGNORED_WORDS:
            continue
        if _STARTS_WITH_METRO_CITY.match(normalize(question[match.start(1) :])):
            continue
        return True
    return False


def resolve_region(question: str, destination: str | None = None) -> ShippingRegion:
    """The destination region: from `destination` when it is not blank, else from the question
    (only the metropolitan mark, only the other-city mark, or unknown)."""
    if destination is not None and destination.strip():
        if METRO_CITY in normalize(destination):
            return ShippingRegion.METRO
        return ShippingRegion.OTHER_CITY
    metro = _METRO_MARK.search(normalize(question)) is not None
    other = _names_another_city(question)
    if metro == other:
        return ShippingRegion.UNKNOWN
    return ShippingRegion.METRO if metro else ShippingRegion.OTHER_CITY


def checked_order_total(order_total: Decimal | None) -> Decimal | None:
    """The order value in cents (half up), or `None`. Anything but a finite `Decimal` above zero
    is a caller error: `ValueError` with a fixed message, without the value."""
    if order_total is None:
        return None
    if not isinstance(order_total, Decimal) or not order_total.is_finite():
        raise ValueError(INVALID_ORDER_TOTAL_MESSAGE)
    cents = order_total.quantize(_CENT, rounding=ROUND_HALF_UP)
    if cents <= 0:
        raise ValueError(INVALID_ORDER_TOTAL_MESSAGE)
    return cents


def shipping_info(region: ShippingRegion, order_total: Decimal | None) -> ShippingInfo:
    """The region and, only in the metropolitan region with an order value, the quote."""
    if region is not ShippingRegion.METRO or order_total is None:
        return ShippingInfo(region=region, order_total=order_total, fee=None, free_shipping=None)
    free = order_total > FREE_SHIPPING_ABOVE
    return ShippingInfo(
        region=region,
        order_total=order_total,
        fee=None if free else METRO_SHIPPING_FEE,
        free_shipping=free,
    )


def _metro_facts(manual: PolicyManual, info: ShippingInfo) -> tuple[Fact, ...]:
    if info.region is ShippingRegion.OTHER_CITY:
        # Neither the fee nor the metropolitan deadline: another city is priced by CEP.
        return (
            make_fact(
                FactKind.POLICY,
                _METRO_ONLY_TEXT,
                "Frete grátis só na região metropolitana",
                METRO_SECTION,
            ),
        )
    facts = [
        chunk_fact(manual.chunk(METRO_SECTION)),
        make_fact(
            FactKind.POLICY,
            _METRO_RULE_TEXT,
            "Frete na região metropolitana de Campo Grande",
            METRO_SECTION,
        ),
        make_fact(FactKind.POLICY, _ORDER_BASE_TEXT, "Valor considerado no frete", METRO_SECTION),
        make_fact(
            FactKind.DEADLINE,
            METRO_DELIVERY_DEADLINE,
            "Prazo de entrega na região metropolitana de Campo Grande",
            METRO_SECTION,
        ),
    ]
    if info.region is ShippingRegion.METRO and info.order_total is not None:
        # The quote facts come right after the rules of §5.1 (spec §5, step 5).
        facts.append(
            make_fact(
                FactKind.PRICE,
                info.order_total,
                "Valor do pedido considerado no frete",
                METRO_SECTION,
            )
        )
        if info.free_shipping:
            facts.append(
                make_fact(FactKind.POLICY, _FREE_ORDER_TEXT, "Frete deste pedido", METRO_SECTION)
            )
        else:
            facts.append(
                make_fact(
                    FactKind.PRICE,
                    METRO_SHIPPING_FEE,
                    "Taxa de entrega deste pedido",
                    METRO_SECTION,
                )
            )
    return tuple(facts)


def shipping_section_facts(
    manual: PolicyManual, section: str, info: ShippingInfo
) -> tuple[Fact, ...]:
    """The facts of §5.1 or §5.2 for the region of `info` (spec §6)."""
    if section == METRO_SECTION:
        return _metro_facts(manual, info)
    if section != OTHER_CITIES_SECTION:
        raise ValueError(f"not a shipping section: {section}")
    if info.region is ShippingRegion.METRO:
        return ()
    return (
        chunk_fact(manual.chunk(section)),
        make_fact(FactKind.POLICY, _SPECIAL_FREIGHT_TEXT, "Frete especial", section),
    )
