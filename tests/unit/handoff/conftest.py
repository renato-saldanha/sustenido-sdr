"""Fixtures for the handoff tests: temp history dir, fixed clock, service and file helpers."""

from __future__ import annotations

import io
import json
import logging
from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from sustenido_sdr.clock import APP_TZ, FixedClock
from sustenido_sdr.config import load_settings
from sustenido_sdr.handoff.service import HandoffService
from sustenido_sdr.logging import configure_logging

SESSION = "k3f9a2x7qm"
OTHER_SESSION = "p7d2m4w9zt"
# The instant of REFERENCE_DATE=2026-02-20T10:00 (contract Configuration).
START = datetime(2026, 2, 20, 10, 0, tzinfo=APP_TZ)


def make_line(
    protocol: str = "ENC-20260220-0001",
    created_at: str = "2026-02-20T10:00:00-04:00",
    session_id: str = SESSION,
    reason: str = "complaint",
    summary: str = "Pedido 8 atrasou e ninguém avisou.",
    order_id: int | None = 8,
    contact: str | None = None,
    status: str = "open",
) -> dict[str, Any]:
    """A handoff record as the dict of one line, in the key order of the file."""
    return {
        "protocol": protocol,
        "created_at": created_at,
        "session_id": session_id,
        "reason": reason,
        "summary": summary,
        "order_id": order_id,
        "contact": contact,
        "status": status,
    }


def dump_line(record: dict[str, Any]) -> str:
    return json.dumps(record, ensure_ascii=False, separators=(",", ":"))


def seed_handoffs(history_dir: Path, lines: Sequence[dict[str, Any] | str]) -> bytes:
    """Write `handoffs.jsonl` with these lines (dicts are dumped, strings go as they are)."""
    history_dir.mkdir(parents=True, exist_ok=True)
    text = "".join((dump_line(line) if isinstance(line, dict) else line) + "\n" for line in lines)
    content = text.encode("utf-8")
    (history_dir / "handoffs.jsonl").write_bytes(content)
    return content


def seed_registro_k3f9_pedido_8(history_dir: Path) -> bytes:
    """Contract state `registro-k3f9-pedido-8`: one open complaint of session k3f9a2x7qm."""
    return seed_handoffs(
        history_dir,
        [
            make_line(
                protocol="ENC-20260220-0001",
                created_at="2026-02-20T10:00:00-04:00",
                session_id=SESSION,
                reason="complaint",
                summary="Pedido 8 atrasou e ninguém avisou.",
                order_id=8,
            )
        ],
    )


def seed_historico_dois_dias(history_dir: Path) -> bytes:
    """Contract state `historico-dois-dias`: three records without contact, over two days."""
    return seed_handoffs(
        history_dir,
        [
            make_line(
                protocol="ENC-20260219-0007",
                created_at="2026-02-19T16:00:00-04:00",
                session_id=OTHER_SESSION,
                reason="human_agent",
                summary="Quer falar com um atendente.",
                order_id=None,
            ),
            make_line(
                protocol="ENC-20260220-0001",
                created_at="2026-02-20T09:00:00-04:00",
                session_id=OTHER_SESSION,
                reason="complaint",
                summary="Pedido 3 veio sem nota.",
                order_id=3,
            ),
            make_line(
                protocol="ENC-20260220-0002",
                created_at="2026-02-20T09:30:00-04:00",
                session_id=OTHER_SESSION,
                reason="complaint",
                summary="Pedido 20 não chegou.",
                order_id=20,
            ),
        ],
    )


def seed_historico_linha_truncada(history_dir: Path) -> bytes:
    """Contract state `historico-linha-truncada`: a valid record, then a cut-off JSON line."""
    return seed_handoffs(
        history_dir,
        [
            make_line(
                protocol="ENC-20260220-0001",
                created_at="2026-02-20T09:00:00-04:00",
                session_id=OTHER_SESSION,
                reason="complaint",
                summary="Pedido 5 chegou riscado.",
                order_id=5,
            ),
            '{"protocol": "ENC-2026',
        ],
    )


def seed_historico_linha_fora_do_esquema(history_dir: Path) -> bytes:
    """Contract state `historico-linha-fora-do-esquema`: valid JSON, reason off the list."""
    return seed_handoffs(history_dir, ['{"protocol": "ENC-20260220-0001", "reason": "refund"}'])


def read_handoffs(history_dir: Path) -> list[dict[str, Any]]:
    """The records of `handoffs.jsonl`, one JSON object per line."""
    text = (history_dir / "handoffs.jsonl").read_bytes().decode("utf-8")
    return [json.loads(line) for line in text.split("\n") if line]


@pytest.fixture
def history_dir(tmp_path: Path) -> Path:
    """A history directory that does not exist yet (the service creates it)."""
    return tmp_path / "history"


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(START)


@pytest.fixture
def make_service(history_dir: Path, clock: FixedClock) -> Callable[..., HandoffService]:
    def build(**kwargs: Any) -> HandoffService:
        return HandoffService(history_dir, clock, **kwargs)

    return build


@pytest.fixture
def service(make_service: Callable[..., HandoffService]) -> HandoffService:
    return make_service()


@pytest.fixture
def log_output(monkeypatch: pytest.MonkeyPatch) -> Iterator[io.StringIO]:
    """The application logger at DEBUG into a buffer; the root logger is restored afterwards."""
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    saved_factory = logging.getLogRecordFactory()
    stream = io.StringIO()
    configure_logging(load_settings(env_file=None), stream=stream)
    yield stream
    root.handlers[:] = saved_handlers
    root.setLevel(saved_level)
    logging.setLogRecordFactory(saved_factory)
