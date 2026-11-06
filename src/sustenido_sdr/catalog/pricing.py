"""PIX price, promotional price and installments (zona vermelha; Regras 4 e 5).

`Decimal` end to end, rounded to the cent half up, never a float (F06 spec §6). The tiers are
those of the manual's section 3.1, as PRD §2 and §6 F06 decided, and not the "parcela mínima de
R$ 100,00" of the manual's section 3 table (F06 spec §3, Suposição 11).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from sustenido_sdr.facts import CENT

PIX_DISCOUNT_PERCENT = Decimal("5")
MAX_INSTALLMENTS = 12
# (first N, last N, minimum installment) of each tier.
INSTALLMENT_TIERS: tuple[tuple[int, int, Decimal], ...] = (
    (1, 3, Decimal("50.00")),
    (4, 6, Decimal("80.00")),
    (7, 12, Decimal("100.00")),
)
_HUNDRED = Decimal("100")


@dataclass(frozen=True)
class InstallmentPlan:
    """The largest interest-free count (1 to 12) and the installment, rounded to the cent."""

    count: int
    amount: Decimal


def _require_decimal(value: object) -> Decimal:
    if not isinstance(value, Decimal):
        raise TypeError("expected a Decimal, never a float")
    return value


def _to_cent(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _discounted(price: Decimal, percent: Decimal) -> Decimal:
    return _to_cent(price * (_HUNDRED - percent) / _HUNDRED)


def pix_price(price: Decimal) -> Decimal:
    """`price × (100 − 5) ÷ 100`, half up. Shown only without a promotion (política 6.2)."""
    return _discounted(_require_decimal(price), PIX_DISCOUNT_PERCENT)


def promotional_price(price: Decimal, percent: Decimal) -> Decimal:
    """`price × (100 − percent) ÷ 100`, half up; the PIX discount never goes on top (Regra 5)."""
    return _discounted(_require_decimal(price), _require_decimal(percent))


def _minimum_installment(count: int) -> Decimal:
    for first, last, minimum in INSTALLMENT_TIERS:
        if first <= count <= last:
            return minimum
    raise ValueError(f"no installment tier for {count}x")


def installment_plan(price: Decimal) -> InstallmentPlan | None:
    """The largest N from 12 down to 1 with `price ≥ minimum(N) × N`; None below R$ 50,00.

    The tier is checked by exact multiplication, before any division or rounding, so the
    installment shown is never below the tier minimum. The total of the installments is never
    a fact (PRD §6 F06).
    """
    base = _require_decimal(price)
    for count in range(MAX_INSTALLMENTS, 0, -1):
        if base >= _minimum_installment(count) * count:
            return InstallmentPlan(count, _to_cent(base / count))
    return None
