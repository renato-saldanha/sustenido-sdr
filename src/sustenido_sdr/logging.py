"""Application logging with masking (PRD §6 F01; Regras 10, 14).

Line format: `<local ISO 8601 time with offset> <LEVEL> <module> [req=<id or ->] <message>`.
Every formatted line (message, arguments, exception text and stack) goes through
`mask_sensitive`, so phones, e-mails and registered secrets never reach the output.
"""

from __future__ import annotations

import logging
import re
import sys
import threading
from contextvars import ContextVar, Token
from datetime import datetime
from typing import TYPE_CHECKING, Any, TextIO

from sustenido_sdr.clock import APP_TZ

if TYPE_CHECKING:
    from sustenido_sdr.config import Settings

MASKED_SECRET = "***"
# Shorter values would mask ordinary words; real keys are far longer.
MIN_SECRET_LENGTH = 4
DEFAULT_LOG_LEVEL = "INFO"
NO_REQUEST_ID = "-"
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s [req=%(request_id)s] %(message)s"

# A space, a dot or a dash. Besides the ASCII hyphen: U+2010..U+2015 (non-breaking hyphen, en and
# em dash, which phone keyboards autocorrect "--" into) and U+2212 (minus sign), or a pasted
# number would go through whole.
_PHONE_SEPARATOR = r"[\s.\u2010-\u2015\u2212-]?"
# Brazilian phone in any usual format: optional +55, optional area code (with or without
# parentheses), 8 or 9 digits with optional separators. Not preceded or followed by a word
# character, so codes such as tracking numbers are left alone.
_PHONE_RE = re.compile(
    r"(?<!\w)"
    rf"(?:\+?55{_PHONE_SEPARATOR})?"
    rf"(?:\(?(?P<ddd>[1-9][0-9])\)?{_PHONE_SEPARATOR})?"
    rf"(?P<prefix>9?[0-9]{{4}}){_PHONE_SEPARATOR}(?P<suffix>[0-9]{{4}})"
    r"(?!\w)"
)
# The local part may start with `_`, `.`, `-` or a non-ASCII letter: a mask that skips those
# would leave the whole address in the log.
_EMAIL_RE = re.compile(
    r"(?<![\w.%+-])(?P<first>[\w.%+-])[\w.%+-]*"
    r"@(?P<domain>[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,})"
)

_request_id: ContextVar[str | None] = ContextVar("request_id", default=None)
_secrets: set[str] = set()
_secrets_lock = threading.Lock()
_HANDLER_MARK = "_sustenido_sdr_handler"
_FACTORY_MARK = "_sustenido_sdr_masking_factory"
# Fields a `LogRecord` always has (plus the ones the formatters add); the rest came from `extra=`.
_STANDARD_RECORD_ATTRIBUTES = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "request_id",
}
# They log every request URL (INFO) and connection detail (DEBUG): a place a credential can leak.
NOISY_HTTP_LOGGERS = ("httpx", "httpcore")
UNFORMATTABLE_MESSAGE = "<log message could not be formatted; details suppressed>"


def register_secret(value: str | None) -> None:
    """Replace this value with `***` in every log line from now on."""
    if value is None:
        return
    value = value.strip()
    if len(value) < MIN_SECRET_LENGTH:
        return
    with _secrets_lock:
        _secrets.add(value)


def mask_phone(text: str) -> str:
    """`(67) 99789-0123` and its variants become `(67) *****-0123`.

    Without an area code the result is `*****-0123`.
    """

    def replace(match: re.Match[str]) -> str:
        masked = f"*****-{match['suffix']}"
        return f"({match['ddd']}) {masked}" if match["ddd"] else masked

    return _PHONE_RE.sub(replace, text)


def mask_email(text: str) -> str:
    """`lucas.mendes@jmail.com` becomes `l***@jmail.com`."""
    return _EMAIL_RE.sub(lambda m: f"{m['first']}***@{m['domain']}", text)


def mask_secrets(text: str) -> str:
    """Every registered secret becomes `***`."""
    with _secrets_lock:
        secrets = sorted(_secrets, key=len, reverse=True)
    for secret in secrets:
        text = text.replace(secret, MASKED_SECRET)
    return text


def mask_sensitive(text: str) -> str:
    """Apply every mask: secrets first, then e-mails, then phones."""
    return mask_phone(mask_email(mask_secrets(text)))


def bind_request_id(request_id: str | None) -> Token[str | None]:
    """Associate a request ID with the current context; returns the token for `reset_request_id`."""
    return _request_id.set(request_id)


def reset_request_id(token: Token[str | None]) -> None:
    """Restore the request ID that was in place before `bind_request_id`."""
    _request_id.reset(token)


def current_request_id() -> str | None:
    return _request_id.get()


class MaskingFormatter(logging.Formatter):
    """Formats the line in local time with the request ID, then masks the whole text."""

    def format(self, record: logging.LogRecord) -> str:
        record.request_id = _request_id.get() or NO_REQUEST_ID
        return mask_sensitive(super().format(record))

    def formatTime(self, record: logging.LogRecord, datefmt: str | None = None) -> str:  # noqa: N802
        return datetime.fromtimestamp(record.created, APP_TZ).isoformat(timespec="milliseconds")


def _install_masking_record_factory() -> None:
    """Mask each record when it is created, so no handler (ours or added later) sees raw data.

    The formatter alone only protects handlers that use it; a handler added later with the
    default formatter would print phones, e-mails and secrets in clear text (Regras 10, 11, 14).
    Covered here: the message, the exception text and the stack. `extra=` is copied onto the
    record only after the factory returns, so `_install_masking_make_record` covers it.
    """
    previous = logging.getLogRecordFactory()
    if getattr(previous, _FACTORY_MARK, False):
        return

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        try:
            record.msg = mask_sensitive(record.getMessage())
        except Exception:  # noqa: BLE001 - fail closed: never keep the raw message
            record.msg = UNFORMATTABLE_MESSAGE
        record.args = None
        if record.exc_info and record.exc_info[0] is not None:
            record.exc_text = mask_sensitive(logging.Formatter().formatException(record.exc_info))
        if record.stack_info:
            record.stack_info = mask_sensitive(record.stack_info)
        return record

    setattr(factory, _FACTORY_MARK, True)
    logging.setLogRecordFactory(factory)


def _install_masking_make_record() -> None:
    """Mask the `str` values passed through `extra=`, which the record factory never sees.

    `Logger.makeRecord` copies them onto the record after the factory ran. The loggers of our own
    modules are created at import time, before `configure_logging`, so a `setLoggerClass`
    subclass would not reach them; wrapping the class method does. Values of any other type
    (dicts, objects) are not inspected: do not pass personal data through `extra=` that way.
    """
    original = logging.Logger.makeRecord
    if getattr(original, _FACTORY_MARK, False):
        return

    def make_record(self: logging.Logger, *args: Any, **kwargs: Any) -> logging.LogRecord:
        record = original(self, *args, **kwargs)
        for name in vars(record).keys() - _STANDARD_RECORD_ATTRIBUTES:
            value = getattr(record, name)
            if isinstance(value, str):
                setattr(record, name, mask_sensitive(value))
        return record

    setattr(make_record, _FACTORY_MARK, True)
    logging.Logger.makeRecord = make_record  # type: ignore[method-assign]


class _MaskingStreamHandler(logging.StreamHandler):  # type: ignore[type-arg]
    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802
        # The default prints the raw message and arguments, which may hold personal data.
        try:
            sys.stderr.write(f"Logging error in {record.name}; details suppressed.\n")
        except Exception:  # noqa: BLE001 - nothing left to report to
            return


def configure_logging(settings: Settings | None = None, *, stream: TextIO | None = None) -> None:
    """Install the masking record factory and handler (replacing a previous handler of ours)."""
    _install_masking_record_factory()
    _install_masking_make_record()
    level = settings.log_level.value if settings is not None else DEFAULT_LOG_LEVEL
    root = logging.getLogger()
    for handler in list(root.handlers):
        if getattr(handler, _HANDLER_MARK, False):
            root.removeHandler(handler)
    handler = _MaskingStreamHandler(stream if stream is not None else sys.stderr)
    setattr(handler, _HANDLER_MARK, True)
    handler.setFormatter(MaskingFormatter(LOG_FORMAT))
    root.addHandler(handler)
    root.setLevel(level)
    for name in NOISY_HTTP_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    if settings is not None:
        for key in (
            settings.google_api_key,
            settings.langfuse_public_key,
            settings.langfuse_secret_key,
        ):
            if key is not None:
                register_secret(key.get_secret_value())
