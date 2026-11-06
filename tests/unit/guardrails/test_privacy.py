"""Output privacy filter (F09 spec §6, Filtro de privacidade; Regras 10, 11 and 14).

Customer data written here is only what the PRD §9 already cites; the full name of customer 2 is
read from the copy of the raw CSV and never written (Regra 29).
"""

from __future__ import annotations

import pytest

from sustenido_sdr.data.models import PersonalIdentifiers
from sustenido_sdr.data.store import DataStore
from sustenido_sdr.guardrails.guard import Guardrails
from sustenido_sdr.guardrails.models import Violation, ViolationKind
from tests.unit.guardrails.conftest import CountingStore

EMAIL = Violation(ViolationKind.CUSTOMER_EMAIL)
PHONE = Violation(ViolationKind.CUSTOMER_PHONE)
FULL_NAME = Violation(ViolationKind.CUSTOMER_FULL_NAME)
CPF = Violation(ViolationKind.CPF)
CARD = Violation(ViolationKind.CARD_NUMBER)
NAME_CONNECTORS = {"da", "de", "do", "das", "dos", "e"}


def test_customer_email_is_blocked(guardrails: Guardrails) -> None:
    assert guardrails.find_personal_data("Pode escrever para lucas.mendes@jmail.com.") == (EMAIL,)
    assert guardrails.find_personal_data("Escreve pro LUCAS.Mendes@JMail.com") == (EMAIL,)


@pytest.mark.parametrize(
    "text",
    ["O telefone é (67) 99789-0123.", "O telefone é 67 99789-0123.", "O telefone é 99789-0123."],
)
def test_customer_phone_is_the_only_violation(guardrails: Guardrails, text: str) -> None:
    assert guardrails.find_personal_data(text) == (PHONE,)


@pytest.mark.parametrize(
    "text",
    [
        "(67) 99789-0123",
        "67 99789-0123",
        "99789-0123",
        "+55 (67) 99789-0123",
        "67997890123",
        "pedido 8 (67) 99789-0123",
        "(67) 9 9789 - 0123",
        # Digits right after the phone: only the Brazilian format catches it.
        "liga no (67) 99789-0123 - 9h às 18h",
    ],
)
def test_customer_phone_formats_are_blocked(guardrails: Guardrails, text: str) -> None:
    assert PHONE in guardrails.find_personal_data(text)


def test_customer_full_name_is_blocked(guardrails: Guardrails, customer_2_name: str) -> None:
    tokens = customer_2_name.split()
    full = guardrails.find_personal_data(f"O pedido está em nome de {customer_2_name}.")
    first_and_last = guardrails.find_personal_data(f"Fala com {tokens[0]} {tokens[-1]} amanhã.")
    assert full == (FULL_NAME,)
    assert first_and_last == (FULL_NAME,)


def test_name_pairs_do_not_cross_punctuation(guardrails: Guardrails, customer_2_name: str) -> None:
    tokens = [token for token in customer_2_name.split() if token.lower() not in NAME_CONNECTORS]
    found = guardrails.find_personal_data(f"Obrigada, {tokens[0]}, {tokens[1]} vem amanhã!")
    assert found == ()


def test_first_name_and_store_contacts_pass(guardrails: Guardrails) -> None:
    text = (
        "Obrigada, Ana! Seu pedido 8 foi enviado. Qualquer coisa, chama no WhatsApp "
        "(67) 3321-4500, liga no (67) 3341-4444 ou escreve para contato@emporiodamusica.com.br."
    )
    assert guardrails.find_personal_data(text) == ()


def test_cities_deadline_and_product_names_pass(guardrails: Guardrails) -> None:
    text = (
        "Para Campo Grande a entrega leva de 1 a 3 dias úteis; para Dourados, vai por PAC, SEDEX "
        "ou Jadlog. Você tem 7 dias para se arrepender, Ana, e o Martin D-28 segue disponível."
    )
    assert guardrails.find_personal_data(text) == ()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Meu CPF é 123.456.789-09.", CPF),
        ("CPF 12345678909", CPF),
        ("Cartão 4111 1111 1111 1111.", CARD),
        ("Cartão 4111-1111-1111-1111.", CARD),
        # 15 digits, in the range of 13 to 19: grouped and glued.
        ("Cartão 3782 822463 10005.", CARD),
        ("Cartão 378282246310005.", CARD),
    ],
)
def test_cpf_and_card_numbers_are_blocked(
    guardrails: Guardrails, text: str, expected: Violation
) -> None:
    assert guardrails.find_personal_data(text) == (expected,)


def test_a_short_number_is_neither_a_card_nor_a_phone(guardrails: Guardrails) -> None:
    # 8 digits (a postal code without the hyphen): below the card range and the 9-digit phone run.
    assert guardrails.find_personal_data("O CEP é 79202333.") == ()


def test_violations_hold_no_personal_value(guardrails: Guardrails, customer_2_name: str) -> None:
    texts = [
        "lucas.mendes@jmail.com",
        "(67) 99789-0123",
        customer_2_name,
        "123.456.789-09",
        "4111 1111 1111 1111",
    ]
    for text in texts:
        violations = guardrails.find_personal_data(text)
        assert len(violations) == 1
        assert [(v.value_kind, v.value) for v in violations] == [(None, None)]
        shown = repr(violations) + str(violations)
        # A bool, so a failure never prints a part of the customer's data.
        leaked = any(part in shown for part in text.split())
        assert not leaked


def test_identifiers_are_read_on_each_check(store: DataStore) -> None:
    counting = CountingStore(store)
    guardrails = Guardrails(counting)  # type: ignore[arg-type]
    assert counting.identifier_reads == 0
    guardrails.find_personal_data("oi")
    assert counting.identifier_reads == 1
    guardrails.validate("oi")
    assert counting.identifier_reads == 2
    kept = [value for value in vars(guardrails).values() if isinstance(value, PersonalIdentifiers)]
    assert kept == []
