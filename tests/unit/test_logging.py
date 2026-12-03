"""Logger: masking of phones, e-mails and secrets, and the line format (SVC-LOGGING-*)."""

from __future__ import annotations

import io
import logging
import re
from collections.abc import Iterator
from datetime import datetime, timedelta

import pytest

from sustenido_sdr.config import Settings, load_settings
from sustenido_sdr.logging import (
    bind_request_id,
    configure_logging,
    mask_email,
    mask_phone,
    register_secret,
    reset_request_id,
)
from tests.conftest import leaks_secret

LINE_RE = re.compile(r"^(?P<ts>\S+) (?P<level>[A-Z]+) (?P<module>\S+) \[req=(?P<req>[^\]]+)\] ")


@pytest.fixture
def log_output(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    """Configure the application logger at DEBUG into a buffer, restoring the root logger after."""
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    monkeypatch.setenv("REFERENCE_DATE", "2026-10-31")
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    saved_factory = logging.getLogRecordFactory()
    http_levels = {name: logging.getLogger(name).level for name in ("httpx", "httpcore")}
    stream = io.StringIO()
    configure_logging(load_settings(env_file=None), stream=stream)
    yield stream
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)
    logging.setLogRecordFactory(saved_factory)
    for name, http_level in http_levels.items():
        logging.getLogger(name).setLevel(http_level)


def _lines(stream: io.StringIO) -> list[str]:
    return [line for line in stream.getvalue().splitlines() if line]


def test_masks_for_a_handler_without_the_masking_formatter(log_output: io.StringIO) -> None:
    """Regras 10, 11, 14: a handler added later with the default formatter sees no raw data."""
    register_secret("TEST-SENTINEL-KEY-0123456789abcdefXYZ")
    plain = io.StringIO()
    logging.getLogger().addHandler(logging.StreamHandler(plain))
    logger = logging.getLogger("sustenido_sdr.test")
    logger.info("telefone %s e e-mail %s", "(67) 99789-0123", "lucas.mendes@jmail.com")
    logger.info("chave TEST-SENTINEL-KEY-0123456789abcdefXYZ na mensagem")
    try:
        raise ValueError("falha para lucas.mendes@jmail.com no (67) 99789-0123")
    except ValueError:
        logger.exception("erro no atendimento")
    logger.warning("origem", stack_info=True)
    text = plain.getvalue()
    for raw in ("99789", "lucas.mendes", "TEST-SENTINEL-KEY-0123456789abcdefXYZ"):
        assert raw not in text
    assert "(67) *****-0123" in text
    assert "l***@jmail.com" in text


def test_masks_text_passed_through_extra(log_output: io.StringIO) -> None:
    """Regras 10, 11, 14: a handler that prints `extra=` fields must not see raw text."""
    register_secret("TEST-SENTINEL-KEY-0123456789abcdefXYZ")
    plain = io.StringIO()
    handler = logging.StreamHandler(plain)
    handler.setFormatter(logging.Formatter("%(message)s | %(texto)s | %(numero)s"))
    logging.getLogger().addHandler(handler)
    logging.getLogger("sustenido_sdr.test").info(
        "msg",
        extra={
            "texto": "fale com (67) 99789-0123 ou lucas.mendes@jmail.com "
            "chave TEST-SENTINEL-KEY-0123456789abcdefXYZ",
            "numero": 42,
        },
    )
    text = plain.getvalue()
    for raw in ("99789", "lucas.mendes", "TEST-SENTINEL-KEY-0123456789abcdefXYZ"):
        assert raw not in text
    assert "(67) *****-0123" in text
    assert "l***@jmail.com" in text
    assert text.strip().endswith("| 42")


def test_http_client_request_lines_stay_out_of_the_log(log_output: io.StringIO) -> None:
    """Regra 14: httpx logs every request URL at INFO; a URL is a place a credential can leak."""
    logging.getLogger("httpx").info("HTTP Request: GET https://example.test/v1beta/models/x")
    logging.getLogger("httpcore.connection").debug("connect_tcp.started host='example.test'")
    assert log_output.getvalue() == ""


def test_masks_phone_formats(log_output: io.StringIO) -> None:
    logger = logging.getLogger("sustenido_sdr.test")
    phones = [
        "(67) 99789-0123",
        "67 99789-0123",
        "+55 (67) 99789-0123",
        "5567997890123",
        "99789-0123",
    ]
    for phone in phones:
        logger.info("cliente informou o telefone " + phone + " na conversa")
    lines = _lines(log_output)
    assert len(lines) == 5
    for line in lines[:4]:
        assert "telefone (67) *****-0123 na conversa" in line
    assert "telefone *****-0123 na conversa" in lines[4]
    assert all("99789" not in line for line in lines)


@pytest.mark.parametrize(
    "raw",
    [
        "(67) 99789\u20110123",  # non-breaking hyphen
        "(67) 99789\u20130123",  # en dash, what a phone keyboard autocorrects "--" into
        "(67) 99789\u20140123",  # em dash
        "(67) 99789\u22120123",  # minus sign
        "67\u201399789\u20130123",
        "+55 67 99789\u20130123",
    ],
)
def test_mask_phone_covers_unicode_dash_separators(raw: str) -> None:
    """Regras 10, 14: a pasted or autocorrected dash must not let the whole number through."""
    assert mask_phone(raw) == "(67) *****-0123"


@pytest.mark.parametrize(
    ("raw", "masked"),
    [
        ("lucas.mendes@jmail.com", "l***@jmail.com"),
        ("joao_silva@jmail.com.br", "j***@jmail.com.br"),
        ("_lucas@jmail.com", "_***@jmail.com"),
        ("-a@b.com", "-***@b.com"),
        ("joão@jmail.com", "j***@jmail.com"),
        ("meu email é _lucas@jmail.com, obrigado", "meu email é _***@jmail.com, obrigado"),
    ],
)
def test_mask_email_covers_unusual_local_parts(raw: str, masked: str) -> None:
    """Regras 11, 14: a local part that starts with `_`, `-` or a non-ASCII letter still hides."""
    assert mask_email(raw) == masked


def test_masks_email(log_output: io.StringIO) -> None:
    logging.getLogger("sustenido_sdr.test").info("e-mail informado: lucas.mendes@jmail.com")
    (line,) = _lines(log_output)
    assert "l***@jmail.com" in line
    assert "lucas.mendes" not in line


def test_message_args_are_masked(log_output: io.StringIO) -> None:
    logging.getLogger("sustenido_sdr.test").warning(
        "cliente %s com e-mail %s", "(67) 99789-0123", "lucas.mendes@jmail.com"
    )
    (line,) = _lines(log_output)
    assert "cliente (67) *****-0123 com e-mail l***@jmail.com" in line


def test_redacts_registered_secret(log_output: io.StringIO, sentinel_key: str) -> None:
    register_secret(sentinel_key)
    logger = logging.getLogger("sustenido_sdr.test")
    logger.debug("chave no texto: " + sentinel_key)
    logger.info("chave como argumento: %s", sentinel_key)
    try:
        raise ValueError("falha com a chave " + sentinel_key)
    except ValueError:
        logger.exception("erro inesperado")
    output = log_output.getvalue()
    assert not leaks_secret(sentinel_key, output)
    assert "chave no texto: ***" in output
    assert "chave como argumento: ***" in output
    assert "ValueError: falha com a chave ***" in output


def test_key_from_settings_is_redacted(monkeypatch: pytest.MonkeyPatch) -> None:
    other_key = "TEST-OTHER-SENTINEL-KEY-9876543210zyxw"
    monkeypatch.setenv("LLM_MODE", "gemini")
    monkeypatch.setenv("GOOGLE_API_KEY", other_key)
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    stream = io.StringIO()
    try:
        configure_logging(load_settings(env_file=None), stream=stream)
        logging.getLogger("sustenido_sdr.test").warning("valor: %s", other_key)
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)
    assert "valor: ***" in stream.getvalue()
    assert not leaks_secret(other_key, stream.getvalue())


def test_langfuse_keys_from_settings_are_redacted_by_configure_logging() -> None:
    # `Settings(...)` built directly skips the registration of `load_settings`, so only
    # `configure_logging` can mask these (Regra 14).
    public, secret = "pk-lf-Zq3Wn8Rt5Yh2Lc7Vb9Xa", "sk-lf-Mk6Pd1Gf4Js8Ue0Nw3Ty"
    settings = Settings(
        _env_file=None,
        llm_mode="gemini",
        google_api_key="TEST-OTHER-GEMINI-KEY-5566778899abcd",
        langfuse_public_key=public,
        langfuse_secret_key=secret,
    )
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    stream = io.StringIO()
    try:
        configure_logging(settings, stream=stream)
        logging.getLogger("sustenido_sdr.test").warning("chaves: %s e %s", public, secret)
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)
    assert "chaves: *** e ***" in stream.getvalue()
    assert not leaks_secret(public, stream.getvalue())
    assert not leaks_secret(secret, stream.getvalue())


def test_line_format_has_local_time_level_module_request_id(log_output: io.StringIO) -> None:
    logger = logging.getLogger("sustenido_sdr.startup")
    token = bind_request_id("req-42")
    try:
        logger.info("com requisição")
    finally:
        reset_request_id(token)
    logger.info("sem requisição")
    first, second = _lines(log_output)

    match = LINE_RE.match(first)
    assert match is not None, first
    assert datetime.fromisoformat(match["ts"]).utcoffset() == timedelta(hours=-4)
    assert (match["level"], match["module"], match["req"]) == (
        "INFO",
        "sustenido_sdr.startup",
        "req-42",
    )
    assert first.endswith("com requisição")
    assert "[req=-] sem requisição" in second


def test_level_filters_lower_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("LOG_LEVEL", "WARNING")
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    stream = io.StringIO()
    try:
        configure_logging(load_settings(env_file=None), stream=stream)
        configure_logging(load_settings(env_file=None), stream=stream)
        logger = logging.getLogger("sustenido_sdr.test")
        logger.info("não aparece")
        logger.warning("aparece")
    finally:
        root.handlers[:] = saved_handlers
        root.setLevel(saved_level)
    lines = _lines(stream)
    assert len(lines) == 1
    assert lines[0].endswith("aparece")
