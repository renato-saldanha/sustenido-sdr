"""Fact contract: types, canonical forms and the allowed-values list (SVC-FACTS-*)."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

import pytest
from pydantic import ValidationError

from sustenido_sdr.facts import Fact, FactKind, allowed_values, format_brl


def _fact(kind: FactKind, value: object) -> Fact:
    return Fact(kind=kind, value=value, label="rótulo de teste", source="products.csv:2")


def test_format_brl_thousands_and_cents() -> None:
    assert format_brl(Decimal("2199")) == "R$ 2.199,00"
    assert format_brl(Decimal("1234567.8")) == "R$ 1.234.567,80"
    assert format_brl(Decimal("87.4")) == "R$ 87,40"
    assert format_brl(Decimal("0")) == "R$ 0,00"


def test_format_brl_rounds_half_up() -> None:
    assert _fact(FactKind.PRICE, Decimal("2199")).canonical == "R$ 2.199,00"
    assert _fact(FactKind.PRICE, Decimal("87.475")).canonical == "R$ 87,48"
    assert _fact(FactKind.PRICE, Decimal("80.775")).canonical == "R$ 80,78"


def test_price_rejects_float() -> None:
    with pytest.raises(ValidationError):
        _fact(FactKind.PRICE, 2199.0)
    with pytest.raises(TypeError):
        format_brl(2199.0)  # type: ignore[arg-type]


@pytest.mark.parametrize("value", [Decimal("-1"), Decimal("NaN"), 2199, "2199"])
def test_price_rejects_non_decimal_or_negative(value: object) -> None:
    with pytest.raises(ValidationError):
        _fact(FactKind.PRICE, value)


def test_percent_canonical() -> None:
    assert _fact(FactKind.PERCENT, Decimal("20")).canonical == "20%"
    assert _fact(FactKind.PERCENT, Decimal("12.5")).canonical == "12,5%"
    assert _fact(FactKind.PERCENT, Decimal("5.00")).canonical == "5%"
    with pytest.raises(ValidationError):
        _fact(FactKind.PERCENT, 12.5)


def test_installments_canonical() -> None:
    assert _fact(FactKind.INSTALLMENTS, 12).canonical == "12x"
    for invalid in (0, True, Decimal("12"), "12"):
        with pytest.raises(ValidationError):
            _fact(FactKind.INSTALLMENTS, invalid)


def test_date_and_time_canonical() -> None:
    assert _fact(FactKind.DATE, date(2026, 2, 28)).canonical == "28/02/2026"
    assert _fact(FactKind.TIME, time(9, 0)).canonical == "09:00"
    with pytest.raises(ValidationError):
        _fact(FactKind.DATE, datetime(2026, 2, 28, 9, 0))
    with pytest.raises(ValidationError):
        _fact(FactKind.TIME, "09:00")


def test_text_kinds_normalized() -> None:
    assert _fact(FactKind.DEADLINE, " 7  dias ").canonical == "7 dias"
    assert _fact(FactKind.ORDER_STATUS, "entregue").canonical == "entregue"
    with pytest.raises(ValidationError):
        _fact(FactKind.POLICY, "   ")
    with pytest.raises(ValidationError):
        _fact(FactKind.NAME, 42)


def test_label_and_source_are_required() -> None:
    with pytest.raises(ValidationError):
        Fact(kind=FactKind.PRICE, value=Decimal("1"), label=" ", source="products.csv:2")
    with pytest.raises(ValidationError):
        Fact(kind=FactKind.PRICE, value=Decimal("1"), label="preço", source="")


def test_fact_kinds_are_the_prd_list_plus_installments() -> None:
    assert {kind.value for kind in FactKind} == {
        "price",
        "stock",
        "promotion",
        "deadline",
        "percent",
        "date",
        "time",
        "contact",
        "order_status",
        "tracking",
        "name",
        "policy",
        "protocol",
        "installments",
    }


def test_allowed_values_union_with_extras() -> None:
    facts = [
        _fact(FactKind.PRICE, Decimal("2199")),
        _fact(FactKind.PRICE, Decimal("2089.05")),
        _fact(FactKind.INSTALLMENTS, 12),
    ]
    values = allowed_values(facts, extra=["R$ 1.000"])
    assert values == {"R$ 2.199,00", "R$ 2.089,05", "12x", "R$ 1.000"}
    assert isinstance(values, frozenset)
    with pytest.raises(AttributeError):
        values.add("R$ 1,00")  # type: ignore[attr-defined]


def test_allowed_values_normalizes_extras() -> None:
    assert allowed_values([], extra=["  (67)   3321-4500 ", "   "]) == {"(67) 3321-4500"}


def test_fact_is_immutable() -> None:
    fact = _fact(FactKind.PRICE, Decimal("2199"))
    with pytest.raises(ValidationError):
        fact.value = Decimal("1")  # type: ignore[misc]
