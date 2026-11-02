"""Shipping rules of the F08 (spec §3, §6): destination region, fee and no quote elsewhere."""

from __future__ import annotations

import pytest

from sustenido_sdr.store_info import ShippingRegion
from sustenido_sdr.store_info.shipping import resolve_region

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
