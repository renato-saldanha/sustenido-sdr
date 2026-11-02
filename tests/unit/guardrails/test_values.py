"""Value extraction: the classes, their canonical form, the reading order and product names."""

from __future__ import annotations

import pytest

from sustenido_sdr.data.store import DataStore
from sustenido_sdr.guardrails.models import ValueKind
from sustenido_sdr.guardrails.values import ValueExtractor, extract_values

MONEY = ValueKind.MONEY
PERCENT = ValueKind.PERCENT
INSTALLMENTS = ValueKind.INSTALLMENTS
DATE = ValueKind.DATE
TIME = ValueKind.TIME
DEADLINE = ValueKind.DEADLINE
PHONE = ValueKind.PHONE
EMAIL = ValueKind.EMAIL
ORDER_NUMBER = ValueKind.ORDER_NUMBER


def values_of(text: str, extractor: ValueExtractor | None = None) -> list[tuple[ValueKind, str]]:
    found = extractor.extract(text) if extractor is not None else extract_values(text)
    return [(value.kind, value.canonical) for value in found]


@pytest.mark.parametrize(
    "text",
    ["R$ 2.199,00", "R$2.199,00", "R$ 2199", "R$ 2.199", "2.199,00", "2199 reais"],
)
def test_money_forms_share_one_canonical_form(text: str) -> None:
    assert values_of(text) == [(MONEY, "R$ 2.199,00")]


@pytest.mark.parametrize("text", ["R$ 1.000", "R$ 1 mil", "1000 reais", "1 mil reais"])
def test_thousands_in_any_spelling_are_the_same_money(text: str) -> None:
    assert values_of(text) == [(MONEY, "R$ 1.000,00")]


def test_money_with_one_decimal_gets_the_cents() -> None:
    assert values_of("R$ 87,5") == [(MONEY, "R$ 87,50")]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("12,50 %", (PERCENT, "12,5%")),
        ("5 por cento", (PERCENT, "5%")),
        ("12,5%", (PERCENT, "12,5%")),
        ("12 X", (INSTALLMENTS, "12x")),
        ("3x", (INSTALLMENTS, "3x")),
    ],
)
def test_percent_and_installments_canonical(text: str, expected: tuple[ValueKind, str]) -> None:
    assert values_of(text) == [expected]


def test_dates_need_the_year() -> None:
    assert values_of("9/11/2026") == [(DATE, "09/11/2026")]
    assert values_of("violão 3/4") == []
    assert values_of("85/15") == []


@pytest.mark.parametrize(
    ("text", "expected"), [("09:00", "09:00"), ("9h", "09:00"), ("9h30", "09:30")]
)
def test_times_in_both_spellings(text: str, expected: str) -> None:
    assert values_of(text) == [(TIME, expected)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("7 dias corridos", ["7 dias"]),
        ("10 dias úteis", ["10 dias úteis"]),
        ("24 horas úteis", ["24 horas úteis"]),
        ("1 a 3 dias úteis", ["1 dia útil", "3 dias úteis"]),
    ],
)
def test_deadline_units_and_qualifiers(text: str, expected: list[str]) -> None:
    assert values_of(text) == [(DEADLINE, value) for value in expected]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("7 (sete) dias corridos", "7 dias"), ("90 (noventa) dias", "90 dias")],
)
def test_deadline_with_number_in_words(text: str, expected: str) -> None:
    assert values_of(text) == [(DEADLINE, expected)]


def test_time_is_not_read_as_deadline() -> None:
    assert values_of("18:00 horas") == [(TIME, "18:00")]


def test_phone_and_email_canonical() -> None:
    assert values_of("(67) 3321-4500") == [(PHONE, "6733214500")]
    assert values_of("+55 67 3321-4500") == [(PHONE, "6733214500")]
    assert values_of("3321-4500") == [(PHONE, "33214500")]
    assert values_of("Contato@EmporioDaMusica.com.br") == [
        (EMAIL, "contato@emporiodamusica.com.br")
    ]


@pytest.mark.parametrize(
    ("text", "expected"),
    [("pedido 8", ["8"]), ("pedido nº 12", ["12"]), ("#12", ["12"]), ("Lei nº 8.078/90", [])],
)
def test_order_numbers_by_cue(text: str, expected: list[str]) -> None:
    assert values_of(text) == [(ORDER_NUMBER, value) for value in expected]


def test_values_follow_the_text_order() -> None:
    assert values_of("Em 12x de R$ 183,25, ou R$ 2.089,05 no PIX (5%), até 09/11/2026.") == [
        (INSTALLMENTS, "12x"),
        (MONEY, "R$ 183,25"),
        (MONEY, "R$ 2.089,05"),
        (PERCENT, "5%"),
        (DATE, "09/11/2026"),
    ]


def test_product_name_fragments_are_not_values(store: DataStore) -> None:
    catalog = ValueExtractor(store.catalog_vocabulary().product_names)
    for text in ("Music Man Bass 4X Electric Bass", "Bass 2X"):
        assert [kind for kind, _ in values_of(text, catalog)] == []
    # Control: without the catalog, the same text is read as an installment.
    assert values_of("Bass 2X") == [(INSTALLMENTS, "2x")]


def test_installments_outside_a_product_name_are_still_read(store: DataStore) -> None:
    catalog = ValueExtractor(store.catalog_vocabulary().product_names)
    assert values_of("Dá pra parcelar em 4x de R$ 1.789,25.", catalog) == [
        (INSTALLMENTS, "4x"),
        (MONEY, "R$ 1.789,25"),
    ]


@pytest.mark.parametrize("text", ["BRJL5544332BR", "(67) *****-0123"])
def test_tracking_codes_and_masked_phones_are_ignored(text: str) -> None:
    assert values_of(text) == []
