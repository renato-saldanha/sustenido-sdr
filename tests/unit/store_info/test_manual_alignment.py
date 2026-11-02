"""Constants and composed facts of the F08 checked against the text of the manual (spec §6, §7).

The expected strings are written by hand from the manual v2.1 (§1.2, §3, §4.1, §4.2, §5.1, §5.2,
§8.1), never taken from the code under test.
"""

from __future__ import annotations

import re
from datetime import time
from decimal import Decimal

from sustenido_sdr.facts import FactKind, format_brl, format_time
from sustenido_sdr.policies import PolicyManual
from sustenido_sdr.store_info import content, shipping, status

ADDRESS = "Rua 14 de Maio, 3200, Centro, Campo Grande/MS, CEP 79202-333"
WHATSAPP = "(67) 3321-4500"
CALLING_LINE = "(67) 3341-4444"
EMAIL = "contato@emporiodamusica.com.br"
PAYMENT_ROWS = (
    ("PIX", "Pagamento à vista"),
    ("Cartão de Débito", "Pagamento à vista"),
    ("Cartão de Crédito", "Até 12x sem juros"),
    ("Boleto Bancário", "Pagamento à vista"),
)
# "7 (sete) dias corridos" in the manual is "7 dias corridos" in the facts.
_SPELLED_NUMBER = re.compile(r" \((?:sete|trinta|noventa)\)")
HOURS_ROWS = {
    "Segunda a Sexta-feira": "09:00 às 18:00",
    "Sábado": "09:00 às 13:00",
    "Domingo e Feriados": "Fechado",
}
MONDAY, SATURDAY, SUNDAY = 0, 5, 6


def _as_written(hours: tuple[time, time] | None) -> str:
    """A day of the weekly rule written like the table of §2."""
    if hours is None:
        return "Fechado"
    return f"{format_time(hours[0])} às {format_time(hours[1])}"


def test_weekly_hours_match_manual_rows(manual: PolicyManual) -> None:
    rows = {row.days: row.hours for row in manual.business_hours}
    assert rows == HOURS_ROWS
    weekdays = {_as_written(status.WEEKLY_HOURS[day]) for day in range(MONDAY, SATURDAY)}
    assert weekdays == {rows["Segunda a Sexta-feira"]}
    assert _as_written(status.WEEKLY_HOURS[SATURDAY]) == rows["Sábado"]
    assert _as_written(status.WEEKLY_HOURS[SUNDAY]) == rows["Domingo e Feriados"]
    text = manual.chunk("2").text
    for days, hours in rows.items():
        assert f"{days}: {hours}" in text


def test_shipping_constants_match_section_5_1(manual: PolicyManual) -> None:
    section = manual.chunk("5.1")
    written = (Decimal("500.00"), Decimal("35.00"))
    assert written == (shipping.FREE_SHIPPING_ABOVE, shipping.METRO_SHIPPING_FEE)
    assert f"pedidos acima de {format_brl(shipping.FREE_SHIPPING_ABOVE)}" in section.text
    assert f"taxa fixa de {format_brl(shipping.METRO_SHIPPING_FEE)}" in section.text
    assert f"Prazo de entrega: {shipping.METRO_DELIVERY_DEADLINE}." in section.text
    assert shipping.METRO_CITY in section.title.lower()


def test_ignored_place_words_are_the_carriers_of_section_5_2(manual: PolicyManual) -> None:
    text = manual.chunk("5.2").text
    assert shipping.IGNORED_PLACE_WORDS == ("PAC", "SEDEX", "Jadlog", "Correios")
    for word in shipping.IGNORED_PLACE_WORDS:
        assert word in text


def test_deadlines_match_manual_text(manual: PolicyManual) -> None:
    cases = (
        ("4.1", "7 (sete) dias corridos", content.RETURN_DEADLINE),
        ("4.2", "30 (trinta) dias corridos", content.DEFECT_DEADLINE),
        ("8.1", "90 (noventa) dias", content.LEGAL_WARRANTY),
    )
    for section, written, constant in cases:
        assert written in manual.chunk(section).text
        assert _SPELLED_NUMBER.sub("", written) == constant


def test_contacts_match_company_data(manual: PolicyManual) -> None:
    facts = content.section_facts(manual, "1.2")
    contacts = [fact.canonical for fact in facts if fact.kind is FactKind.CONTACT]
    assert contacts == [ADDRESS, WHATSAPP, CALLING_LINE, EMAIL]
    company = manual.company
    assert (company.whatsapp, company.phone, company.email) == (WHATSAPP, CALLING_LINE, EMAIL)
    assert f"Endereço: {ADDRESS}" in manual.chunk("1.2").text


def test_payment_rows_are_the_manual_rows(manual: PolicyManual) -> None:
    rows = tuple((row.method, row.conditions) for row in manual.payment_methods)
    assert rows == PAYMENT_ROWS
    facts = content.section_facts(manual, "3")
    assert len(facts) == len(PAYMENT_ROWS)
    for fact, (method, conditions) in zip(facts, PAYMENT_ROWS, strict=True):
        assert fact.kind is FactKind.POLICY
        assert fact.canonical.startswith(f"{method}: {conditions}; ")
        assert fact.label == f"Forma de pagamento: {method}"
        assert fact.source == "manual §3"


def test_excluded_sections_exist(manual: PolicyManual) -> None:
    assert content.EXCLUDED_SECTIONS == ("1", "7.1", "7.2", "7.3", "10")
    titles = [manual.chunk(section).title for section in content.EXCLUDED_SECTIONS]
    assert titles == [
        "Sobre a Empório da Música",
        "Diretrizes de Atendimento",
        "Fluxo de Atendimento Padrão",
        "Situações Especiais",
        "Disposições Finais",
    ]
