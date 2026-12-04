"""The LangChain handler of the tracer: one generation per chat model call, with a safe error.

The handler of the SDK writes `str(error)` into the status of the OpenTelemetry span, a field the
export mask does not reach, and the error of the Gemini SDK can carry the request (Regra 14). This
subclass swaps the error for its type name before the SDK sees it.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from langfuse.langchain import CallbackHandler


class ModelCallError(Exception):
    """What the trace records of a failed model call: only the name of the error type."""


class SanitizedCallbackHandler(CallbackHandler):
    def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        parent_run_id: UUID | None = None,
        **kwargs: Any,  # LangChain passes provider-specific options through untyped kwargs
    ) -> Any:
        return super().on_llm_error(
            ModelCallError(type(error).__name__),
            run_id=run_id,
            parent_run_id=parent_run_id,
            **kwargs,
        )
