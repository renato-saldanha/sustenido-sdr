"""The log of the Langfuse SDK and of OpenTelemetry, reduced to one fixed warning (F16 spec §3).

The OTLP exporter logs the body of the response when a send fails, and the SDK logs the text of
exceptions. Neither may reach the chat log (Regra 14; PRD §6 F16 asks for the error type only), so
the two loggers stop propagating and a handler of ours turns each record into a fixed line.
Importing this module imports neither the SDK nor OpenTelemetry.
"""

from __future__ import annotations

import logging

SDK_LOGGERS = ("langfuse", "opentelemetry")
# The logger the record came from, and the exception type (or the level, when there is none).
SDK_LOG_MESSAGE = "Langfuse SDK problem in %s (%s)"
TRACING_LOGGER_NAME = "sustenido_sdr.tracing"
_HANDLER_MARK = "_sustenido_sdr_sdk_log_handler"

logger = logging.getLogger(TRACING_LOGGER_NAME)


class _FixedWarningHandler(logging.Handler):
    """Replaces each SDK record by the fixed warning: the message and arguments are dropped."""

    def emit(self, record: logging.LogRecord) -> None:
        exc_type = record.exc_info[0] if record.exc_info else None
        kind = exc_type.__name__ if exc_type is not None else record.levelname
        logger.warning(SDK_LOG_MESSAGE, record.name, kind)


def quiet_sdk_logs() -> None:
    """Put the SDK loggers at WARNING, keep them from propagating and attach the fixed handler.

    Safe to call twice: the handler is attached once.
    """
    for name in SDK_LOGGERS:
        sdk_logger = logging.getLogger(name)
        sdk_logger.setLevel(logging.WARNING)
        sdk_logger.propagate = False
        if not any(getattr(handler, _HANDLER_MARK, False) for handler in sdk_logger.handlers):
            handler = _FixedWarningHandler(logging.WARNING)
            setattr(handler, _HANDLER_MARK, True)
            sdk_logger.addHandler(handler)
