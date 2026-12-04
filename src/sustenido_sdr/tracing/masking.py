"""The export mask: every text that leaves for Langfuse goes through the logger's mask (F16).

The hook of the SDK (`mask_otel_spans`) sees the final attributes of every span of a batch, the ones
the SDK builds from the observations and the ones the LangChain handler builds from the prompts, so
nothing escapes by taking another path. It fails closed: if the mask raises, the SDK drops the whole
batch, and the exception it logs carries a fixed text, never the one that failed (Regras 10, 11
and 14).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

from langfuse.types import MaskOtelSpansParams, MaskOtelSpansResult, OtelSpanPatch

MASK_FAILURE_MESSAGE = "Trace masking failed (%s); batch dropped"

logger = logging.getLogger("sustenido_sdr.tracing")

MaskText = Callable[[str], str]
SpanMask = Callable[..., MaskOtelSpansResult]


class TraceMaskError(Exception):
    """The mask failed on a batch. The text is fixed: the original error may carry the data."""


def _mask_decoded(value: Any, mask: MaskText) -> Any:
    """Mask every text of a decoded JSON value, keys included; numbers and booleans stay."""
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, list):
        return [_mask_decoded(item, mask) for item in value]
    if isinstance(value, dict):
        return {mask(key): _mask_decoded(item, mask) for key, item in value.items()}
    return value


def _mask_text(text: str, mask: MaskText) -> str:
    """Mask a text attribute; one that holds a JSON text, list or object is masked decoded.

    The SDK sends the prompt, the answer and the metadata encoded as JSON with `ensure_ascii`:
    `ã` arrives as `\\u00e3` and a line break as `\\n`. Masked as encoded text, an address is cut
    at the escape and its start stays in the trace, so the texts are masked after decoding and
    the value is encoded again only when something changed (Regra 14).
    """
    try:
        decoded = json.loads(text)
    except ValueError:
        return mask(text)
    if not isinstance(decoded, str | list | dict):
        return mask(text)
    masked = _mask_decoded(decoded, mask)
    return text if masked == decoded else json.dumps(masked, ensure_ascii=False)


def _mask_value(value: Any, mask: MaskText) -> Any:
    """Mask a text, or each text of a sequence; anything else (numbers, booleans) is as it is."""
    if isinstance(value, str):
        return _mask_text(value, mask)
    if isinstance(value, tuple | list) and all(isinstance(item, str) for item in value):
        return tuple(_mask_text(item, mask) for item in value)
    return value


def build_span_mask(mask: MaskText) -> SpanMask:
    """The `mask_otel_spans` hook that applies `mask` to every text attribute of every span."""

    def mask_spans(*, params: MaskOtelSpansParams) -> MaskOtelSpansResult:
        failure: str | None = None
        try:
            patches: dict[Any, OtelSpanPatch | None] = {}
            for identifier, span in params.spans.items():
                changes = {}
                for key, value in span.attributes.items():
                    masked = _mask_value(value, mask)
                    if masked != value:
                        changes[key] = masked
                if changes:
                    patches[identifier] = OtelSpanPatch(set_attributes=changes)
            return MaskOtelSpansResult(span_patches=patches)
        except Exception as error:  # noqa: BLE001 - fail closed: the batch is dropped
            failure = type(error).__name__
        # Raised outside the `except`: the original error stays neither as cause nor as context.
        logger.warning(MASK_FAILURE_MESSAGE, failure)
        raise TraceMaskError("Trace masking failed")

    return mask_spans
