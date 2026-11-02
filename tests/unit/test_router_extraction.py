"""Deterministic extraction of the order number and the phone (F04 spec §6; Regras 10, 11, 14)."""

from __future__ import annotations

import pytest

from sustenido_sdr.router.extraction import Extraction, extract, mask_phones
from sustenido_sdr.router.models import Awaiting

LEAK_MARKER = "99789"
MASKED = "(67) *****-0123"
PHONE_FORMATS = [
    ("(67) 99789-0123", "67997890123", MASKED),
    ("67 99789-0123", "67997890123", MASKED),
    ("+55 (67) 99789-0123", "67997890123", MASKED),
    ("5567997890123", "67997890123", MASKED),
    ("67 9 9789-0123", "67997890123", MASKED),
    ("99789-0123", "997890123", "*****-0123"),
    ("(67) 3321-4500", "6733214500", "(67) *****-4500"),
]
ALL_AWAITING: list[Awaiting | None] = [None, *Awaiting]


def _order_id(message: str, awaiting: Awaiting | None = None) -> int | None:
    return extract(message, awaiting).order_id


def test_order_id_after_pedido_cue() -> None:
    assert _order_id("cadê meu pedido 8?") == 8


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("pedido #12", 12),
        ("Pedido nº 15", 15),
        ("PEDIDO N° 15", 15),
        ("pedido n.º 15", 15),
        ("o número do pedido é 3", 3),
        ("o numero do pedido e 3", 3),
        ("meu pedido é o 7", 7),
        ("pedido: 21", 21),
        ("pedido - 22", 22),
        ("pedido eh 4", 4),
        ("#12", 12),
        ("nº 15", 15),
        ("pedido 8, meu telefone é 67 99789-0123", 8),
        ("pedido 123456", 123456),
        ("pedido 12.", 12),
    ],
)
def test_order_id_cues_and_fillers(message: str, expected: int) -> None:
    assert _order_id(message) == expected


@pytest.mark.parametrize(
    "message",
    [
        "quero 2 violões",
        "fiz um pedido de 3 itens",
        "pedido 1234567",
        "pedido 0",
        "pedido 000",
        "violões até R$ 1.000",
        "pedido 8a",
        "pedido 12,5",
        "pedido 1.5",
        "o rastreio BRXX1234567BR",
        "pedido",
    ],
)
def test_order_id_not_extracted(message: str) -> None:
    assert _order_id(message) is None


def test_first_order_id_wins() -> None:
    assert _order_id("pedidos 3 e 8") == 3
    assert _order_id("pedido 0 e pedido 5") == 5


def test_at_most_three_fillers_between_cue_and_number() -> None:
    assert _order_id("pedido : é número 5") == 5
    assert _order_id("pedido : - é número 5") is None


@pytest.mark.parametrize("awaiting", ALL_AWAITING)
def test_isolated_number_needs_awaiting_order_id(awaiting: Awaiting | None) -> None:
    expected = 8 if awaiting is Awaiting.ORDER_ID else None
    assert _order_id("8", awaiting) == expected
    assert _order_id("8.", awaiting) == expected


def test_isolated_number_with_text_is_not_isolated() -> None:
    assert _order_id("8 violões", Awaiting.ORDER_ID) is None
    assert _order_id("1234567", Awaiting.ORDER_ID) is None
    assert _order_id("0", Awaiting.ORDER_ID) is None


@pytest.mark.parametrize(("raw", "digits", "masked"), PHONE_FORMATS)
def test_phone_formats_recognized(raw: str, digits: str, masked: str) -> None:
    result = extract(f"meu número é {raw}", None)
    assert result.phone is not None
    assert result.phone.reveal_digits() == digits
    assert result.phone.masked == masked
    assert result.masked_message == f"meu número é {masked}"
    assert mask_phones(raw) == masked


@pytest.mark.parametrize("dash", ["‐", "‑", "‒", "–", "—", "―", "−"])
def test_phone_unicode_dashes_masked(dash: str) -> None:
    text = f"meu número é (67) 99789{dash}0123"
    assert mask_phones(text) == f"meu número é {MASKED}"
    assert extract(text, None).phone is not None


@pytest.mark.parametrize(
    "text",
    [
        "o rastreio BRXX1234567BR",
        (
            "o rastreio BRXX1234567BR do pedido 123456 de R$ 2.199,00, "
            "o Martin D-28 e o código 12345678"
        ),
        "R$ 2.199,00",
        "12345678",
        "D-28",
        "pedido 123456",
        "a data é 2026-11-06",
        "violões até R$ 1.000",
        "a entrega é dia 06/11/2026 às 14",
        "tracking BR123456BR e pedido 12345 e 4567",
    ],
)
def test_non_phones_left_alone(text: str) -> None:
    assert mask_phones(text) == text
    assert extract(text, None).phone is None
    assert extract(text, None).masked_message == text


# Formats the phone expressions do not recognize: the safety net masks them all the same.
UNRECOGNIZED_PHONES = [
    "(67) 9 9789 - 0123",
    "67 99789-01234",
    "9978901230123",
    "pedido 8 fone 99789/0123",
    "67 99789_0123",
    "6７99789-0123",
    "ABC99789-0123",
    "99789-0123X",
    "_99789-0123",
    "123456789012345",
]


@pytest.mark.parametrize("text", UNRECOGNIZED_PHONES)
def test_long_digit_run_in_unrecognized_format_is_masked(text: str) -> None:
    for masked in (mask_phones(text), extract(text, None).masked_message):
        assert LEAK_MARKER not in masked
        assert "0123" not in masked
        assert not any(char.isdigit() for char in masked.replace("pedido 8", ""))


@pytest.mark.parametrize("text", UNRECOGNIZED_PHONES)
def test_safety_net_masks_but_does_not_extract_a_phone(text: str) -> None:
    result = extract(text, Awaiting.PHONE)
    assert result.phone is None
    assert not result.answers_awaiting


def test_safety_net_keeps_the_order_number_and_the_rest_of_the_text() -> None:
    result = extract("pedido 8 fone 99789/0123 obrigado", None)
    assert result.order_id == 8
    assert result.masked_message.startswith("pedido 8 fone ")
    assert result.masked_message.endswith(" obrigado")
    assert LEAK_MARKER not in result.masked_message


def test_safety_net_digits_are_never_an_order_id() -> None:
    assert extract("pedido 99789/0123", None).order_id is None


def test_safety_net_masking_is_idempotent() -> None:
    once = mask_phones("fone 67 99789-01234 e 9978901230123")
    assert mask_phones(once) == once


def test_fixed_line_without_area_code_is_not_a_phone() -> None:
    assert mask_phones("3321-4500") == "3321-4500"
    assert extract("3321-4500", Awaiting.PHONE).phone is None


@pytest.mark.parametrize("awaiting", ALL_AWAITING)
def test_isolated_phone_needs_awaiting_phone(awaiting: Awaiting | None) -> None:
    result = extract("(67) 99789-0123", awaiting)
    if awaiting is Awaiting.PHONE:
        assert result.phone is not None
        assert result.phone.reveal_digits() == "67997890123"
        assert result.answers_awaiting
    else:
        assert result.phone is None
        assert not result.answers_awaiting
    assert result.masked_message == MASKED


@pytest.mark.parametrize("awaiting", ALL_AWAITING)
def test_embedded_phone_always_extracted(awaiting: Awaiting | None) -> None:
    result = extract("pedido 8, meu telefone é 67 99789-0123", awaiting)
    assert result.phone is not None
    assert result.phone.reveal_digits() == "67997890123"
    assert result.order_id == 8
    assert result.masked_message == f"pedido 8, meu telefone é {MASKED}"
    assert not result.answers_awaiting


def test_isolated_phone_with_punctuation_counts_as_isolated() -> None:
    result = extract("  (67) 99789-0123. ", Awaiting.PHONE)
    assert result.answers_awaiting
    assert result.phone is not None


def test_isolated_number_answers_awaiting_only_for_order_id() -> None:
    assert extract("8", Awaiting.ORDER_ID).answers_awaiting
    assert not extract("8", Awaiting.PHONE).answers_awaiting
    assert not extract("8", None).answers_awaiting
    assert not extract("pedido 8", Awaiting.ORDER_ID).answers_awaiting
    assert extract("pedido 8", Awaiting.ORDER_ID).order_id == 8


def test_phone_digits_are_never_an_order_id() -> None:
    for text in ("pedido 67 99789-0123", "pedido (67) 99789-0123", "pedido 67997890123"):
        result = extract(text, None)
        assert result.phone is not None
        assert result.order_id is None


def test_first_phone_wins_and_all_are_masked() -> None:
    text = "ligue (67) 99789-0123 ou (11) 98877-6655"
    result = extract(text, None)
    assert result.phone is not None
    assert result.phone.reveal_digits() == "67997890123"
    assert result.masked_message == "ligue (67) *****-0123 ou (11) *****-6655"


def test_plus_55_without_area_code_keeps_the_prefix_out_of_the_phone() -> None:
    assert LEAK_MARKER not in mask_phones("+55 99789-0123")


def test_masking_is_idempotent() -> None:
    once = mask_phones(f"pedido 8, meu telefone é {MASKED} e *****-0123")
    assert once == f"pedido 8, meu telefone é {MASKED} e *****-0123"
    assert mask_phones(once) == once
    assert extract(once, Awaiting.PHONE).phone is None


def test_extraction_result_never_shows_the_full_phone() -> None:
    result: Extraction = extract("meu telefone é 67 99789-0123", None)
    assert LEAK_MARKER not in repr(result)
    assert LEAK_MARKER not in result.masked_message
