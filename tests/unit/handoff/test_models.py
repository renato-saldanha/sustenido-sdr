"""Handoff types: the validated request, the file record schema and the outcome."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import pytest
from pydantic import ValidationError

from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.handoff.models import (
    HandoffOutcome,
    HandoffOutcomeStatus,
    HandoffReason,
    HandoffRecord,
    HandoffRequest,
)

SESSION = "k3f9a2x7qm"
CAMPO_GRANDE = timezone(timedelta(hours=-4))

# Hand-written line, in the key order of the spec (section 6).
LINE: dict[str, Any] = {
    "protocol": "ENC-20260220-0001",
    "created_at": "2026-02-20T10:00:00-04:00",
    "session_id": SESSION,
    "reason": "complaint",
    "summary": "Pedido 8 atrasou e ninguém avisou.",
    "order_id": 8,
    "contact": None,
    "status": "open",
}


def _request(**overrides: Any) -> HandoffRequest:
    fields: dict[str, Any] = {"session_id": SESSION, "reason": "complaint", "summary": "Atrasou."}
    fields.update(overrides)
    return HandoffRequest(**fields)


def test_reasons_are_the_closed_list_of_the_prd() -> None:
    assert {reason.value for reason in HandoffReason} == {
        "complaint",
        "human_agent",
        "warranty",
        "special_freight",
        "data_deletion",
        "return_confirmation",
        "out_of_reach",
        "other",
    }


def test_outcome_statuses() -> None:
    assert {status.value for status in HandoffOutcomeStatus} == {
        "registered",
        "duplicate",
        "confirmation_required",
        "failed",
    }


def test_request_defaults_and_immutability() -> None:
    request = _request()
    assert request.reason is HandoffReason.COMPLAINT
    assert request.order_id is None
    assert request.contact is None
    assert request.confirmed is False
    with pytest.raises(ValidationError):
        request.summary = "outro"  # type: ignore[misc]


@pytest.mark.parametrize("session_id", ["abc", "a" * 65, "k3f9 a2x7qm", "k3f9a2x7q!", ""])
def test_request_rejects_bad_session_format(session_id: str) -> None:
    with pytest.raises(ValidationError):
        _request(session_id=session_id)


@pytest.mark.parametrize("order_id", [0, -1, 1000000, True, 8.5, "8"])
def test_request_rejects_bad_order_id(order_id: object) -> None:
    with pytest.raises(ValidationError):
        _request(order_id=order_id)


@pytest.mark.parametrize("order_id", [1, 999999])
def test_request_accepts_order_id_bounds(order_id: int) -> None:
    assert _request(order_id=order_id).order_id == order_id


def test_request_rejects_reason_outside_the_list() -> None:
    with pytest.raises(ValidationError):
        _request(reason="refund")


def test_request_rejects_a_confirmation_that_is_not_a_bool() -> None:
    with pytest.raises(ValidationError):
        _request(confirmed="sim")


def test_validation_error_does_not_echo_personal_input() -> None:
    with pytest.raises(ValidationError) as error:
        _request(session_id="abc", contact="67 99789-0123", summary="CPF 123.456.789-09")
    text = str(error.value)
    assert "99789" not in text
    assert "123.456.789-09" not in text


def test_record_round_trips_the_spec_line() -> None:
    record = HandoffRecord.model_validate(LINE)
    assert record.created_at == datetime(2026, 2, 20, 10, 0, tzinfo=CAMPO_GRANDE)
    assert list(record.to_json_dict()) == list(LINE)
    assert record.to_json_dict() == LINE


def test_record_ignores_extra_fields() -> None:
    assert HandoffRecord.model_validate({**LINE, "extra": 1}).to_json_dict() == LINE


@pytest.mark.parametrize(
    "change",
    [
        {"protocol": "ENC-2026-0001"},
        {"protocol": "enc-20260220-0001"},
        {"protocol": "ENC-20260219-0001"},  # date digits differ from created_at
        {"protocol": "ENC-20260220-0000"},
        {"created_at": "2026-02-20T10:00:00"},  # no offset
        {"created_at": "ontem"},
        {"session_id": "abc"},
        {"reason": "refund"},
        {"summary": ""},
        {"summary": "a" * 301},
        {"order_id": 0},
        {"order_id": 1000000},
        {"order_id": "8"},
        {"contact": 123},
        {"status": "closed"},
    ],
)
def test_record_rejects_what_breaks_the_schema(change: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        HandoffRecord.model_validate({**LINE, **change})


@pytest.mark.parametrize("missing", list(LINE))
def test_record_needs_every_non_nullable_field(missing: str) -> None:
    line = {key: value for key, value in LINE.items() if key != missing}
    if missing in {"order_id", "contact"}:
        # Nullable fields may be absent from the line: absent means null.
        assert HandoffRecord.model_validate(line).to_json_dict()[missing] is None
    else:
        with pytest.raises(ValidationError):
            HandoffRecord.model_validate(line)


def test_record_protocol_date_is_the_local_date() -> None:
    late = {**LINE, "created_at": "2026-02-20T23:30:00-04:00"}
    assert HandoffRecord.model_validate(late).protocol == "ENC-20260220-0001"
    # 03:30 UTC of the 21st is still the 20th in Campo Grande.
    utc_line = {**LINE, "created_at": "2026-02-21T03:30:00+00:00"}
    assert HandoffRecord.model_validate(utc_line).protocol == "ENC-20260220-0001"


def test_outcome_registered_property() -> None:
    fact = Fact(kind=FactKind.PROTOCOL, value="ENC-20260220-0001", label="p", source="s")
    registered = HandoffOutcome(
        status=HandoffOutcomeStatus.REGISTERED, protocol="ENC-20260220-0001", facts=(fact,)
    )
    assert registered.registered is True
    duplicate = HandoffOutcome(status=HandoffOutcomeStatus.DUPLICATE, protocol="ENC-20260220-0001")
    assert duplicate.registered is True
    for status in (HandoffOutcomeStatus.CONFIRMATION_REQUIRED, HandoffOutcomeStatus.FAILED):
        assert HandoffOutcome(status=status).registered is False


def test_outcome_defaults_and_immutability() -> None:
    outcome = HandoffOutcome(status=HandoffOutcomeStatus.FAILED)
    assert outcome.protocol is None
    assert outcome.facts == ()
    assert outcome.ask_contact is False
    assert outcome.contact_recorded is False
    with pytest.raises(ValidationError):
        outcome.protocol = "x"  # type: ignore[misc]


def test_request_repr_does_not_show_summary_or_contact() -> None:
    request = _request(summary="Cliente pediu retorno urgente", contact="(67) 99789-0123")
    shown = repr(request) + str(request)
    assert "retorno urgente" not in shown
    assert "99789" not in shown


def test_summary_limit_is_defined_once_and_shared_with_sanitize() -> None:
    from sustenido_sdr.handoff import models, sanitize

    assert models.SUMMARY_MAX_CHARS == 300
    assert sanitize.SUMMARY_MAX_CHARS is models.SUMMARY_MAX_CHARS
    assert not hasattr(models, "RECORD_SUMMARY_MAX_CHARS")
