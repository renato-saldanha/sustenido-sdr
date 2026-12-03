"""The export mask: every text that leaves for Langfuse goes through the logger's mask (F16).

The hook of the SDK (`mask_otel_spans`) sees the final attributes of every span of a batch, the ones
the SDK builds from the observations and the ones the LangChain handler builds from the prompts, so
nothing escapes by taking another path. It fails closed: if the mask raises, the SDK drops the whole
batch, and the exception it logs carries a fixed text, never the one that failed (Regras 10, 11
and 14).
"""

from __future__ import annotations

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


def _mask_value(value: Any, mask: MaskText) -> Any:
    """Mask a text, or each text of a sequence; anything else (numbers, booleans) is as it is.

    The SDK sends the prompt, the answer and the metadata encoded as JSON text. The mask only
    swaps digits, letters and `*` inside the text, so the quotes and the keys of the JSON stay and
    the value is still valid JSON.
    """
    if isinstance(value, str):
        return mask(value)
    if isinstance(value, tuple | list) and all(isinstance(item, str) for item in value):
        return tuple(mask(item) for item in value)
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
