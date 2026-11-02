"""Handoff summary and contact sanitization (SVC-SANITIZE-*, SVC-CONTACT-*)."""

from __future__ import annotations

import pytest

from sustenido_sdr.handoff.sanitize import (
    EMPTY_SUMMARY_TEXT,
    REMOVED_MARK,
    SUMMARY_MAX_CHARS,
    normalize_contact,
    sanitize_summary,
)

# Oracle written by hand from the F10 spec (section 6), never derived from the code.
# 67997890173 has a mobile shape (DDD 67, third digit 9) and valid CPF check digits;
# 67997890123 has the same shape but invalid check digits, so it is a real phone number.
CPF_SHAPED_LIKE_MOBILE = "67997890173"
REAL_MOBILE_DIGITS = "67997890123"


def test_constants_follow_the_spec() -> None:
    assert SUMMARY_MAX_CHARS == 300
    assert REMOVED_MARK == "[removido]"
    assert EMPTY_SUMMARY_TEXT == "Resumo não informado."


def test_cpf_formatted_and_plain_are_removed() -> None:
    text = "Meu CPF é 123.456.789-09 e o da minha mãe é 98765432100."
    assert sanitize_summary(text) == "Meu CPF é [removido] e o da minha mãe é [removido]."


@pytest.mark.parametrize(
    "card",
    [
        "4111 1111 1111 1111",
        "5500-0000-0000-0004",
        "4111.1111.1111.1111",
        "4111111111111111",
        "4222222222222",
        "6304000000000000000",
    ],
)
def test_card_numbers_13_to_19_digits_are_removed(card: str) -> None:
    assert sanitize_summary(f"Cartão {card} no site.") == "Cartão [removido] no site."


def test_twelve_digits_are_neither_card_nor_cpf() -> None:
    assert sanitize_summary("Código 123456789012 do lote.") == "Código 123456789012 do lote."


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("senha: abc123", "senha: [removido]"),
        ("Minha senha: abc123 e o cvv 987.", "Minha senha: [removido] e o cvv [removido]."),
        ("Password=xyz", "Password=[removido]"),
        ("o pin é 4321, ok", "o pin é [removido], ok"),
        ("código de segurança 123!", "código de segurança [removido]!"),
        ("CVC eh 555;", "CVC eh [removido];"),
    ],
)
def test_password_value_after_keyword_is_removed(text: str, expected: str) -> None:
    assert sanitize_summary(text) == expected


def test_password_keyword_needs_word_boundary() -> None:
    assert sanitize_summary("O pino do violão quebrou.") == "O pino do violão quebrou."


def test_phone_is_masked_and_protocol_is_preserved() -> None:
    text = "Me liga no (67) 99789-0123, é sobre o protocolo ENC-20260219-0007."
    assert sanitize_summary(text) == (
        "Me liga no (67) *****-0123, é sobre o protocolo ENC-20260219-0007."
    )


def test_protocol_followed_by_a_number_is_not_taken_for_a_card() -> None:
    text = "Protocolo ENC-20260219-0007 12 do pedido."
    assert sanitize_summary(text) == text


def test_email_is_masked_in_summary() -> None:
    text = "Pode responder para fulana.teste@exemplo.com sobre o protocolo ENC-20260219-0007."
    assert sanitize_summary(text) == (
        "Pode responder para f***@exemplo.com sobre o protocolo ENC-20260219-0007."
    )


def test_email_masking_keeps_the_final_period() -> None:
    assert sanitize_summary("Escreva para fulana.teste@exemplo.com.") == (
        "Escreva para f***@exemplo.com."
    )


def test_ordinary_values_are_preserved() -> None:
    text = (
        "Pedido 8 de R$ 2.199,00, rastreio BRJL5544332BR, previsão 28/02/2026, "
        "CEP 79202-333, troca em 7 dias."
    )
    assert sanitize_summary(text) == text


def test_sanitizes_before_truncating() -> None:
    text = "a" * 290 + " 4111111111111111" + "b" * 13
    assert len(text) == 320
    result = sanitize_summary(text)
    assert len(result) <= SUMMARY_MAX_CHARS
    assert not any(char.isdigit() for char in result)


def test_truncates_to_300_with_ellipsis() -> None:
    result = sanitize_summary("a" * 450)
    assert len(result) == 300
    assert result == "a" * 299 + "…"


def test_exactly_300_characters_is_kept() -> None:
    assert sanitize_summary("a" * 300) == "a" * 300


def test_whitespace_is_collapsed() -> None:
    assert sanitize_summary("  Pedido   8\n atrasou \t ") == "Pedido 8 atrasou"


@pytest.mark.parametrize("blank", ["", "   ", "\n\t "])
def test_blank_summary_becomes_fixed_text(blank: str) -> None:
    assert sanitize_summary(blank) == "Resumo não informado."


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("67 99789-0123", "(67) 99789-0123"),
        ("+55 (67) 99789-0123", "(67) 99789-0123"),
        ("5567997890123", "(67) 99789-0123"),
        ("(67) 3321-4500", "(67) 3321-4500"),
        ("67 3321 4500", "(67) 3321-4500"),
        ("556733214500", "(67) 3321-4500"),
        ("99789-0123", "99789-0123"),
        ("3321-4500", "3321-4500"),
    ],
)
def test_contact_phone_formats_are_normalized(raw: str, expected: str) -> None:
    assert normalize_contact(raw) == expected


def test_contact_email_is_lowercased() -> None:
    assert normalize_contact(" Fulana.Teste@Exemplo.com ") == "fulana.teste@exemplo.com"


@pytest.mark.parametrize("raw", ["123.456.789-09", "4111 1111 1111 1111"])
def test_contact_with_cpf_or_card_is_discarded(raw: str) -> None:
    assert normalize_contact(raw) is None


def test_contact_eleven_digits_forming_valid_cpf_is_discarded() -> None:
    assert normalize_contact(CPF_SHAPED_LIKE_MOBILE) is None
    assert normalize_contact(REAL_MOBILE_DIGITS) == "(67) 99789-0123"


@pytest.mark.parametrize(
    "raw",
    [
        "me liga",
        "abc@",
        "123",
        "",
        "   ",
        "a@b",
        "fulana@exemplo",
        "(07) 99789-0123",
        "(67) 69789-0123",
        "(67) 6321-4500",
        "(67) 1321-4500",
        "9321-4500",
        "12345678",
        "67 99789-0123 ramal 5",
    ],
)
def test_contact_garbage_is_discarded(raw: str) -> None:
    assert normalize_contact(raw) is None


def test_contact_email_over_254_characters_is_discarded() -> None:
    assert normalize_contact("a" * 250 + "@exemplo.com") is None
    assert normalize_contact("a" * 40 + "@exemplo.com") == "a" * 40 + "@exemplo.com"
