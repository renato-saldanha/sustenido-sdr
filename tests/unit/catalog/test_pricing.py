"""PIX, promotional price and installments in Decimal, half up (zona vermelha; Regras 4 e 5).

Oracle: the PRD numbers (PRD §6 F06, §9 F06), the tiers of the manual's section 3.1 and the raw
`price_brl` and `discount_percent` texts of the CSVs.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

import pytest

from sustenido_sdr.catalog.pricing import (
    InstallmentPlan,
    installment_plan,
    pix_price,
    promotional_price,
)
from tests.unit.data.helpers import raw_rows

CENT = Decimal("0.01")
# Manual §3.1, as PRD §6 F06 decided: (first N, last N, minimum installment).
TIERS = ((1, 3, Decimal("50.00")), (4, 6, Decimal("80.00")), (7, 12, Decimal("100.00")))


def _half_up(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _minimum(count: int) -> Decimal:
    return next(minimum for first, last, minimum in TIERS if first <= count <= last)


def _n_by_rounded_installment(price: Decimal) -> int | None:
    """The other reading of the tiers: compare the installment already rounded."""
    for count in range(12, 0, -1):
        if _half_up(price / count) >= _minimum(count):
            return count
    return None


def test_pix_is_five_percent_off_half_up() -> None:
    for row in raw_rows("products"):
        price = Decimal(row["price_brl"])
        assert pix_price(price) == _half_up(price * Decimal("0.95")), row["product_id"]
    assert pix_price(Decimal("2199.00")) == Decimal("2089.05")
    assert pix_price(Decimal("11499.00")) == Decimal("10924.05")
    # 349,90 × 0,95 = 332,405: half up gives 332,41 (half even would give 332,40).
    assert pix_price(Decimal("349.90")) == Decimal("332.41")


@pytest.mark.parametrize(
    ("price", "plan"),
    [
        ("2199.00", InstallmentPlan(12, Decimal("183.25"))),
        ("159.90", InstallmentPlan(3, Decimal("53.30"))),
        # 349,90 ÷ 4 = 87,475, rounded half up to 87,48.
        ("349.90", InstallmentPlan(4, Decimal("87.48"))),
        ("11499.00", InstallmentPlan(12, Decimal("958.25"))),
    ],
)
def test_installments_pick_the_largest_n_of_the_tiers(price: str, plan: InstallmentPlan) -> None:
    assert installment_plan(Decimal(price)) == plan


@pytest.mark.parametrize(
    ("price", "count"),
    [
        ("50.00", 1),
        ("99.99", 1),
        ("100.00", 2),
        ("150.00", 3),
        ("319.99", 3),
        ("320.00", 4),
        ("480.00", 6),
        ("699.99", 6),
        ("700.00", 7),
        ("1200.00", 12),
    ],
)
def test_tier_boundaries(price: str, count: int) -> None:
    plan = installment_plan(Decimal(price))
    assert plan is not None
    assert plan.count == count
    assert plan.amount >= _minimum(count)


def test_price_below_fifty_has_no_plan() -> None:
    assert installment_plan(Decimal("49.99")) is None


@pytest.mark.parametrize(
    ("price", "percent", "promotional", "plan"),
    [
        # The 4 active promotions (PRD §6 F06): 127, 121, 90 and 94.
        ("359.00", "10", Decimal("323.10"), InstallmentPlan(4, Decimal("80.78"))),
        ("549.00", "20", Decimal("439.20"), InstallmentPlan(5, Decimal("87.84"))),
        ("2399.00", "18", Decimal("1967.18"), InstallmentPlan(12, Decimal("163.93"))),
        ("5999.00", "8", Decimal("5519.08"), InstallmentPlan(12, Decimal("459.92"))),
    ],
)
def test_promotional_prices(
    price: str, percent: str, promotional: Decimal, plan: InstallmentPlan
) -> None:
    assert promotional_price(Decimal(price), Decimal(percent)) == promotional
    # 323,10 ÷ 4 = 80,775, rounded half up to 80,78.
    assert installment_plan(promotional) == plan


def test_exact_and_rounded_tier_checks_agree_on_the_data() -> None:
    prices = {row["product_id"]: Decimal(row["price_brl"]) for row in raw_rows("products")}
    table = list(prices.values())
    promotional = [
        _half_up(prices[row["product_id"]] * (100 - Decimal(row["discount_percent"])) / 100)
        for row in raw_rows("promotions")
    ]
    assert (len(table), len(promotional)) == (65, 25)
    for price in [*table, *promotional]:
        plan = installment_plan(price)
        assert plan is not None
        assert plan.count == _n_by_rounded_installment(price), price


@pytest.mark.parametrize(
    "call",
    [
        lambda: pix_price(2199.0),
        lambda: promotional_price(549.0, Decimal("20")),
        lambda: promotional_price(Decimal("549.00"), 20.0),
        lambda: installment_plan(2199.0),
    ],
)
def test_float_is_refused(call: object) -> None:
    with pytest.raises(TypeError):
        call()  # type: ignore[operator]
