"""The export mask hook: text, sequences, JSON, other types and the closed failure (F16 spec §3)."""

from __future__ import annotations

import json
import logging
from types import MappingProxyType

import pytest
from langfuse.types import (
    MaskOtelSpansParams,
    MaskOtelSpansResult,
    OtelSpanData,
    OtelSpanIdentifier,
    OtelSpanPatch,
)

from sustenido_sdr.logging import mask_sensitive, register_secret
from sustenido_sdr.tracing.masking import TraceMaskError, build_span_mask

PHONE = "(67) 99789-0123"
MASKED_PHONE = "(67) *****-0123"
EMAIL = "lucas.mendes@jmail.com"
MASKED_EMAIL = "l***@jmail.com"
SECRET = "chave-segredo-sintetica-0001"
IDENTIFIER = OtelSpanIdentifier(trace_id="a" * 32, span_id="b" * 16)


def _params(attributes: dict[str, object]) -> MaskOtelSpansParams:
    span = OtelSpanData(
        trace_id=IDENTIFIER.trace_id,
        span_id=IDENTIFIER.span_id,
        parent_span_id=None,
        name="chat-turn",
        instrumentation_scope_name="langfuse-sdk",
        instrumentation_scope_version=None,
        attributes=MappingProxyType(attributes),  # type: ignore[arg-type]
        resource_attributes=MappingProxyType({}),
    )
    return MaskOtelSpansParams(spans=MappingProxyType({IDENTIFIER: span}))


def _patched(attributes: dict[str, object]) -> dict[str, object]:
    result = build_span_mask(mask_sensitive)(params=_params(attributes))
    assert isinstance(result, MaskOtelSpansResult)
    patch = result.span_patches.get(IDENTIFIER)
    return dict(patch.set_attributes) if patch is not None else {}


def test_masks_text_attributes() -> None:
    register_secret(SECRET)
    patched = _patched({"langfuse.observation.input": f"{PHONE} {EMAIL} {SECRET}"})
    assert patched == {"langfuse.observation.input": f"{MASKED_PHONE} {MASKED_EMAIL} ***"}


def test_masks_json_encoded_values_and_keeps_them_valid_json() -> None:
    register_secret(SECRET)
    encoded = json.dumps([{"role": "user", "content": f"{PHONE} e {EMAIL} e {SECRET}"}])
    patched = _patched({"langfuse.observation.input": encoded})
    decoded = json.loads(str(patched["langfuse.observation.input"]))
    assert decoded == [{"role": "user", "content": f"{MASKED_PHONE} e {MASKED_EMAIL} e ***"}]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("meu e-mail é joão.sintetico@jmail.com", "meu e-mail é j***@jmail.com"),
        (
            [{"role": "user", "content": "e-mail joão.sintetico@jmail.com"}],
            [{"role": "user", "content": "e-mail j***@jmail.com"}],
        ),
    ],
    ids=["json-string", "json-messages"],
)
def test_masks_an_accented_email_inside_json_encoded_values(
    value: object, expected: object
) -> None:
    """The SDK encodes with `ensure_ascii`, so `ã` arrives as `\\u00e3`. Masked as encoded text,
    the address was cut at the escape: `jo` stayed in the trace and the value stopped being valid
    JSON (Regra 14)."""
    patched = _patched({"langfuse.observation.input": json.dumps(value)})
    assert json.loads(str(patched["langfuse.observation.input"])) == expected


def test_masks_text_sequences_item_by_item() -> None:
    patched = _patched({"tags": (PHONE, "sem dado", EMAIL)})
    assert patched == {"tags": (MASKED_PHONE, "sem dado", MASKED_EMAIL)}


def test_leaves_other_types_and_clean_text_alone() -> None:
    attributes = {"count": 2, "flag": True, "ratio": 0.5, "numbers": (1, 2), "text": "limpo"}
    assert _patched(attributes) == {}


def test_failure_drops_the_batch_with_a_fixed_error_and_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class SecretCarryingError(Exception):
        pass

    def broken(text: str) -> str:
        raise SecretCarryingError(f"original text {text}")

    mask_spans = build_span_mask(broken)
    with (
        caplog.at_level(logging.WARNING, logger="sustenido_sdr.tracing"),
        pytest.raises(TraceMaskError) as raised,
    ):
        mask_spans(params=_params({"langfuse.observation.input": f"{PHONE} {SECRET}"}))
    assert str(raised.value) == "Trace masking failed"
    assert raised.value.__cause__ is None
    assert raised.value.__context__ is None
    assert "Trace masking failed (SecretCarryingError); batch dropped" in caplog.messages
    assert "original text" not in caplog.text
    assert "99789" not in caplog.text


def test_patches_use_the_identifier_of_the_snapshot() -> None:
    result = build_span_mask(mask_sensitive)(params=_params({"text": PHONE}))
    assert isinstance(result, MaskOtelSpansResult)
    assert list(result.span_patches) == [IDENTIFIER]
    assert isinstance(result.span_patches[IDENTIFIER], OtelSpanPatch)
