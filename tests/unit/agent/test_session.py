"""Opening and resuming a session in process (F05 spec §5; PRD §6 F05; Regra 15).

Red zone: an ID the server did not issue is refused, and refusing it creates no file.
"""

from __future__ import annotations

import pytest

from sustenido_sdr.agent import (
    InvalidSessionIdError,
    ReplyStatus,
    SessionNotFoundError,
)
from sustenido_sdr.agent.pipeline import Agent
from sustenido_sdr.session.ids import SESSION_ID_LENGTH
from tests.unit.agent.conftest import Harness

UNISSUED_ID = "aaaaaa"
MALFORMED_ID = "../aaaaaa"


def test_construction_reads_and_writes_nothing(harness: Harness) -> None:
    Agent(harness.components)

    assert harness.files() == []
    assert harness.router_model.requests == []
    assert harness.writer_model.requests == []


def test_open_session_issues_an_id_with_both_files(harness: Harness) -> None:
    start = harness.agent.open_session()

    assert len(start.session_id) == SESSION_ID_LENGTH
    assert harness.components.sessions.require_session(start.session_id) == start.session_id
    assert start.recent_messages == ()
    assert harness.files() == [
        f"sessions/{start.session_id}.json",
        f"sessions/{start.session_id}.state.json",
    ]


def test_each_open_session_is_a_new_one(harness: Harness) -> None:
    first = harness.agent.open_session().session_id
    second = harness.agent.open_session().session_id

    assert first != second


def test_resume_session_returns_the_last_messages(harness: Harness) -> None:
    session_id = harness.introduced()
    files_before = harness.files()

    start = harness.agent.resume_session(session_id)

    assert start.session_id == session_id
    assert [(message.role.value, message.text[:10]) for message in start.recent_messages] == [
        ("customer", "oi"),
        ("assistant", "Oi! Eu sou"),
    ]
    assert harness.files() == files_before


def test_resume_session_returns_the_window_of_twelve_messages(harness: Harness) -> None:
    session_id = harness.open()
    for number in range(8):
        harness.ask(session_id, f"oi {number}", ["chat"], draft="Tô por aqui!")

    start = harness.agent.resume_session(session_id)

    assert len(start.recent_messages) == 12
    assert start.recent_messages[-2].text == "oi 7"


def test_resume_returns_the_customer_message_already_masked(harness: Harness) -> None:
    session_id = harness.introduced()
    harness.ask(session_id, "meu número é (67) 99789-0124", ["chat"], draft="Anotado!")

    start = harness.agent.resume_session(session_id)

    texts = [message.text for message in start.recent_messages]
    assert "meu número é (67) *****-0124" in texts
    assert not any("99789" in text for text in texts)


def test_unknown_or_malformed_id_creates_no_file(harness: Harness) -> None:
    with pytest.raises(SessionNotFoundError) as unknown:
        harness.agent.resume_session(UNISSUED_ID)
    with pytest.raises(InvalidSessionIdError) as malformed:
        harness.agent.resume_session(MALFORMED_ID)

    assert unknown.value.code == "SESSION_NOT_FOUND"
    assert malformed.value.code == "INVALID_SESSION_ID"
    assert harness.files() == []
    assert not list(harness.history_dir.rglob("*aaaaaa*"))


def test_reply_in_a_session_the_server_did_not_issue(harness: Harness) -> None:
    harness.route(["chat"], 0.95)

    with pytest.raises(SessionNotFoundError):
        harness.agent.reply(UNISSUED_ID, "oi")

    assert harness.router_model.requests == []
    assert harness.files() == []


def test_reply_in_a_malformed_session_id(harness: Harness) -> None:
    with pytest.raises(InvalidSessionIdError):
        harness.agent.reply(MALFORMED_ID, "oi")

    assert harness.files() == []


def test_an_id_with_the_wrong_case_is_not_the_issued_one(harness: Harness) -> None:
    session_id = harness.open()

    with pytest.raises(SessionNotFoundError):
        harness.agent.resume_session(session_id.upper())


@pytest.mark.parametrize("message", ["", "   ", "\n\t"])
def test_an_empty_message_is_a_value_error(harness: Harness, message: str) -> None:
    session_id = harness.open()

    with pytest.raises(ValueError, match="empty"):
        harness.agent.reply(session_id, message)

    assert harness.router_model.requests == []


def test_the_reply_is_immutable_and_has_the_documented_fields(harness: Harness) -> None:
    session_id = harness.open()
    reply = harness.ask(session_id, "oi", ["chat"], confidence=0.95)

    assert reply.status is ReplyStatus.ANSWERED
    assert reply.session_id == session_id
    with pytest.raises(AttributeError):
        reply.text = "outro"  # type: ignore[misc]
