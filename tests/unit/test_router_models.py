"""Router types and the model-output schema (F04 spec §6; Regras 4, 10, 20)."""

from __future__ import annotations

import json
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from sustenido_sdr.router.models import (
    AccessoryType,
    Entities,
    Intent,
    PhoneNumber,
    PolicyTopic,
    RouterModelOutput,
    RoutingResult,
)

PHONE_DIGITS = "67997890123"
LEAK_MARKER = "99789"
MASKED = "(67) *****-0123"


def _valid_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "intents": ["product", "policy"],
        "confidence": 0.92,
        "product": "GD20",
        "category": None,
        "max_price_brl": None,
        "policy_topic": "shipping",
        "accessory_type": None,
        "clarification_question": None,
    }
    payload.update(overrides)
    return payload


def _parse(payload: dict[str, Any] | str) -> RouterModelOutput:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    return RouterModelOutput.from_model_text(text)


def _result(**overrides: Any) -> RoutingResult:
    fields: dict[str, Any] = {
        "intents": (Intent.ORDER,),
        "deferred_intents": (),
        "confidence": 0.95,
        "entities": Entities(order_id=8, phone=PhoneNumber(PHONE_DIGITS)),
        "needs_clarification": False,
        "clarification_question": None,
        "proceeded_with_best_guess": False,
        "fallback": False,
        "model_calls": 1,
        "masked_message": f"pedido 8, meu telefone é {MASKED}",
    }
    fields.update(overrides)
    return RoutingResult(**fields)


def test_phone_number_repr_and_str_are_masked() -> None:
    phone = PhoneNumber(PHONE_DIGITS)
    assert phone.masked == MASKED
    assert str(phone) == MASKED
    assert LEAK_MARKER not in repr(phone)
    assert phone.reveal_digits() == PHONE_DIGITS


def test_phone_number_without_area_code_is_masked_without_it() -> None:
    phone = PhoneNumber("997890123")
    assert phone.masked == "*****-0123"
    assert phone.reveal_digits() == "997890123"


def test_phone_number_compares_by_digits_and_is_immutable() -> None:
    assert PhoneNumber(PHONE_DIGITS) == PhoneNumber(PHONE_DIGITS)
    assert PhoneNumber(PHONE_DIGITS) != PhoneNumber("67997890124")
    phone = PhoneNumber(PHONE_DIGITS)
    with pytest.raises(AttributeError):
        phone.digits = "1"  # type: ignore[attr-defined]


@pytest.mark.parametrize("digits", ["", "12345", "6799789012a", "1" * 12])
def test_phone_number_rejects_invalid_digits(digits: str) -> None:
    with pytest.raises(ValueError, match="phone"):
        PhoneNumber(digits)


def test_routing_result_serializes_masked_phone_only() -> None:
    result = _result()
    dumped = result.model_dump()
    as_json = result.model_dump_json()
    assert dumped["entities"]["phone"] == MASKED
    assert json.loads(as_json)["entities"]["phone"] == MASKED
    for text in (repr(result), str(result), as_json, str(dumped)):
        assert LEAK_MARKER not in text
        assert PHONE_DIGITS not in text


def test_routing_result_json_has_the_documented_shape() -> None:
    data = json.loads(_result().model_dump_json())
    assert data["intents"] == ["order"]
    assert data["deferred_intents"] == []
    assert data["entities"]["order_id"] == 8
    assert set(data) == {
        "intents",
        "deferred_intents",
        "confidence",
        "entities",
        "needs_clarification",
        "clarification_question",
        "proceeded_with_best_guess",
        "fallback",
        "model_calls",
        "masked_message",
    }


def test_routing_result_is_immutable() -> None:
    result = _result()
    with pytest.raises(ValidationError):
        result.confidence = 0.1  # type: ignore[misc]
    with pytest.raises(ValidationError):
        result.entities.order_id = 9  # type: ignore[misc]


def test_routing_result_limits() -> None:
    with pytest.raises(ValidationError):
        _result(intents=(Intent.PRODUCT, Intent.POLICY, Intent.ORDER))
    with pytest.raises(ValidationError):
        _result(intents=())
    with pytest.raises(ValidationError):
        _result(confidence=1.2)
    with pytest.raises(ValidationError):
        _result(model_calls=3)


def test_model_output_valid_example() -> None:
    output = _parse(_valid_payload())
    assert output.intents == [Intent.PRODUCT, Intent.POLICY]
    assert output.confidence == pytest.approx(0.92)
    assert output.product == "GD20"
    assert output.policy_topic is PolicyTopic.SHIPPING
    assert output.accessory_type is None
    assert output.max_price_brl is None
    assert output.clarification_question is None


def test_model_output_rejects_unknown_intent() -> None:
    with pytest.raises(ValueError):
        _parse(_valid_payload(intents=["pricing"]))


def test_model_output_rejects_confidence_out_of_range_and_bool() -> None:
    for bad in (1.7, -0.1, True, False, "0.9", None):
        with pytest.raises(ValueError):
            _parse(_valid_payload(confidence=bad))
    assert _parse(_valid_payload(confidence=1)).confidence == 1
    assert _parse(_valid_payload(confidence=0)).confidence == 0


def test_model_output_rejects_empty_intents() -> None:
    for bad in ([], "product", None, ["product"] * 7):
        with pytest.raises(ValueError):
            _parse(_valid_payload(intents=bad))


def test_model_output_rejects_unknown_topic_and_accessory() -> None:
    with pytest.raises(ValueError):
        _parse(_valid_payload(policy_topic="pricing"))
    with pytest.raises(ValueError):
        _parse(_valid_payload(accessory_type="keychain"))


def test_model_output_rejects_long_clarification() -> None:
    assert _parse(_valid_payload(clarification_question="a" * 200))
    with pytest.raises(ValueError):
        _parse(_valid_payload(clarification_question="a" * 201))
    with pytest.raises(ValueError):
        _parse(_valid_payload(product="a" * 101))
    with pytest.raises(ValueError):
        _parse(_valid_payload(category="a" * 61))


def test_model_output_ignores_order_id_and_phone_keys() -> None:
    output = _parse(_valid_payload(order_id=99, phone="67997890123", surprise=1))
    assert not hasattr(output, "order_id")
    assert not hasattr(output, "phone")
    assert "order_id" not in output.model_dump()


def test_model_output_rejects_non_object_and_garbage() -> None:
    for text in ("não é json", "[]", "null", "", "{", '"product"'):
        with pytest.raises(ValueError):
            RouterModelOutput.from_model_text(text)


@pytest.mark.parametrize(
    ("raw_price", "expected"),
    [
        ('"max_price_brl": 1000.5', Decimal("1000.50")),
        ('"max_price_brl": "1500,75"', Decimal("1500.75")),
        ('"max_price_brl": "2199.00"', Decimal("2199.00")),
        ('"max_price_brl": 1000', Decimal("1000.00")),
        ('"max_price_brl": 87.475', Decimal("87.48")),
        ('"max_price_brl": 1000000', Decimal("1000000.00")),
    ],
)
def test_max_price_is_decimal_never_float(raw_price: str, expected: Decimal) -> None:
    text = '{"intents": ["product"], "confidence": 0.9, ' + raw_price + "}"
    price = RouterModelOutput.from_model_text(text).max_price_brl
    assert isinstance(price, Decimal)
    assert price == expected


@pytest.mark.parametrize(
    "bad_fragment",
    ["0", "-5", "1000000.01", "true", "[]", '"abc"', '"1,2,3"', '"0"', '"-5"', '"1000000.01"'],
)
def test_max_price_rejects_invalid_values(bad_fragment: str) -> None:
    text = '{"intents": ["product"], "confidence": 0.9, "max_price_brl": ' + bad_fragment + "}"
    with pytest.raises(ValueError):
        RouterModelOutput.from_model_text(text)


def test_model_output_strips_code_fence() -> None:
    body = json.dumps(_valid_payload())
    for wrapped in (f"```json\n{body}\n```", f"```\n{body}\n```", f"  ```JSON\n{body}```  "):
        assert _parse(wrapped).intents == [Intent.PRODUCT, Intent.POLICY]


def test_accessory_labels_in_portuguese() -> None:
    assert AccessoryType.STRINGS.label == "cordas"
    assert AccessoryType.PICKS.label == "palhetas"
    assert AccessoryType.CASES.label == "cases e capas"
    assert AccessoryType.OTHER.label == "acessórios"
    assert {item.value for item in AccessoryType} == {
        "strings",
        "picks",
        "cables",
        "cases",
        "pedals",
        "amplifiers",
        "tuners",
        "straps",
        "capos",
        "drumsticks",
        "stands",
        "other",
    }
    assert all(item.label for item in AccessoryType)


def test_closed_lists_match_the_spec() -> None:
    assert {item.value for item in Intent} == {
        "product",
        "policy",
        "order",
        "human",
        "out_of_scope",
        "chat",
    }
    assert {item.value for item in PolicyTopic} == {
        "hours",
        "contact",
        "payment",
        "returns",
        "shipping",
        "warranty",
        "campaigns",
        "privacy",
        "other",
    }


def test_entity_text_normalized_and_blank_is_none() -> None:
    output = _parse(_valid_payload(product="  Takamine \n  GD20  ", category="   "))
    assert output.product == "Takamine GD20"
    assert output.category is None
    entities = Entities(product="  Takamine   GD20 ", category="")
    assert entities.product == "Takamine GD20"
    assert entities.category is None


def test_entities_round_max_price_half_up() -> None:
    assert Entities(max_price=Decimal("87.475")).max_price == Decimal("87.48")
    with pytest.raises(ValidationError):
        Entities(max_price=Decimal("0"))


def test_order_id_bounds() -> None:
    assert Entities(order_id=1).order_id == 1
    assert Entities(order_id=999999).order_id == 999999
    for bad in (0, 1_000_000, -3):
        with pytest.raises(ValidationError):
            Entities(order_id=bad)
