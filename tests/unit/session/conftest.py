"""Fixtures of the session tests: temp history, fixed clock, failing writer, raw file helpers."""

from __future__ import annotations

import errno
import json
from datetime import datetime
from pathlib import Path

import pytest

from sustenido_sdr.clock import APP_TZ, FixedClock

NOW = datetime(2026, 10, 31, 10, 0, tzinfo=APP_TZ)
NOW_ISO = "2026-10-31T10:00:00-04:00"
QUARANTINE_STAMP = "20261031T100000"
# Synthetic phone (Regra 29); its middle digits must never reach the disk.
PHONE = "(67) 99789-0123"
PHONE_MIDDLE = "99789"


class FailingWriter:
    """The replaceable file writer that always fails with "no space left on device"."""

    def __init__(self) -> None:
        self.calls = 0

    def write_json(self, path: Path, payload: object) -> None:
        self.calls += 1
        raise OSError(errno.ENOSPC, "No space left on device")


@pytest.fixture
def history_dir(tmp_path: Path) -> Path:
    path = tmp_path / "history"
    path.mkdir()
    return path


@pytest.fixture
def clock() -> FixedClock:
    return FixedClock(NOW)


@pytest.fixture
def failing_writer() -> FailingWriter:
    return FailingWriter()


def read_raw(path: Path) -> dict:
    """The file as plain JSON, read without any code of the package."""
    return json.loads(path.read_text(encoding="utf-8"))


def write_raw(path: Path, content: dict | str) -> None:
    """Seed a file in the documented format (F11 spec §6), or raw text for corrupt cases."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    path.write_text(text, encoding="utf-8")


def tree(directory: Path) -> list[str]:
    """Every entry under the directory, relative and sorted."""
    return sorted(p.relative_to(directory).as_posix() for p in directory.rglob("*"))


def files_containing(directory: Path, needle: str) -> list[str]:
    """Names of the files under the directory (any depth) whose bytes contain the text."""
    data = needle.encode("utf-8")
    return [
        p.relative_to(directory).as_posix()
        for p in directory.rglob("*")
        if p.is_file() and data in p.read_bytes()
    ]


def seed_messages(history_dir: Path, session_id: str, count: int, *, created_at: str = NOW_ISO):
    """Write a messages file with `count` messages `n001`... in the documented format."""
    messages = [
        {
            "role": "customer" if index % 2 == 0 else "assistant",
            "text": f"n{index + 1:03d}",
            "at": NOW_ISO,
        }
        for index in range(count)
    ]
    write_raw(
        history_dir / "sessions" / f"{session_id}.json",
        {"version": 1, "session_id": session_id, "created_at": created_at, "messages": messages},
    )


@pytest.fixture
def store(history_dir: Path, clock: FixedClock):
    from sustenido_sdr.session.store import SessionStore

    return SessionStore(history_dir, clock)


@pytest.fixture
def session_id(store) -> str:
    return store.create_session()


def messages_path(history_dir: Path, session_id: str) -> Path:
    return history_dir / "sessions" / f"{session_id}.json"


def state_path(history_dir: Path, session_id: str) -> Path:
    return history_dir / "sessions" / f"{session_id}.state.json"
