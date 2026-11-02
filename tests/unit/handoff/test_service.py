"""Handoff service: confirmation, protocol, deduplication, facts, failure, logs and factory."""

from __future__ import annotations

import io
import threading
import time
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from filelock import FileLock
from pydantic import ValidationError

from sustenido_sdr.clock import FixedClock
from sustenido_sdr.config import load_settings
from sustenido_sdr.facts import Fact, FactKind, allowed_values
from sustenido_sdr.handoff import HandoffService as ExportedService
from sustenido_sdr.handoff.models import HandoffOutcomeStatus, HandoffReason, HandoffRequest
from sustenido_sdr.handoff.service import (
    FAILURE_MESSAGE,
    build_handoff_service,
)
from tests.unit.handoff.conftest import (
    OTHER_SESSION,
    SESSION,
    START,
    make_line,
    read_handoffs,
    seed_handoffs,
)

MESSAGE = "Cliente chateado: o pedido 8 atrasou e ninguém avisou."
FAILURE_TEXT = (
    "Não consegui registrar agora. Chama a equipe no WhatsApp (67) 3321-4500 que eles resolvem."
)
NON_COMPLAINT_REASONS = [
    reason for reason in HandoffReason if reason is not HandoffReason.COMPLAINT
]


def _request(**overrides: Any) -> HandoffRequest:
    fields: dict[str, Any] = {
        "session_id": SESSION,
        "reason": HandoffReason.COMPLAINT,
        "summary": MESSAGE,
        "order_id": 8,
    }
    fields.update(overrides)
    return HandoffRequest(**fields)


def _at(clock: FixedClock, hour: int, minute: int = 0, second: int = 0) -> None:
    """Move the fixed clock to this time of 20/02/2026 (America/Campo_Grande)."""
    clock.advance(START.replace(hour=hour, minute=minute, second=second) - clock.now())


def _canonical(facts: tuple[Fact, ...], kind: FactKind) -> list[str]:
    return [fact.canonical for fact in facts if fact.kind is kind]


def test_public_api_and_fixed_texts() -> None:
    import sustenido_sdr.handoff as handoff

    assert handoff.OFFER_QUESTION == "Quer que eu encaminhe para a equipe?"
    assert handoff.CONTACT_QUESTION == "Quer deixar um telefone ou e-mail pra gente te chamar?"
    assert handoff.RETURN_NOTICE == "retorno em até 24 horas úteis"
    assert handoff.RETURN_DEADLINE == "24 horas úteis"
    assert handoff.STORE_WHATSAPP == "(67) 3321-4500"
    assert handoff.FAILURE_MESSAGE == FAILURE_TEXT
    for name in handoff.__all__:
        assert hasattr(handoff, name), name


def test_complaint_registers_without_confirmation(
    service: ExportedService, history_dir: Path
) -> None:
    outcome = service.request(_request())
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert outcome.protocol == "ENC-20260220-0001"
    assert outcome.registered is True
    assert read_handoffs(history_dir) == [
        {
            "protocol": "ENC-20260220-0001",
            "created_at": "2026-02-20T10:00:00-04:00",
            "session_id": SESSION,
            "reason": "complaint",
            "summary": MESSAGE,
            "order_id": 8,
            "contact": None,
            "status": "open",
        }
    ]


def test_complaint_outcome_facts_follow_fact_contract(service: ExportedService) -> None:
    outcome = service.request(_request())
    assert all(isinstance(fact, Fact) for fact in outcome.facts)
    assert _canonical(outcome.facts, FactKind.PROTOCOL) == ["ENC-20260220-0001"]
    assert _canonical(outcome.facts, FactKind.DEADLINE) == ["24 horas úteis"]
    assert outcome.return_notice == "retorno em até 24 horas úteis"
    assert outcome.offer_question is None
    assert outcome.failure_message is None
    assert outcome.ask_contact is True
    assert outcome.contact_recorded is False
    # What the F09 validator extracts from the facts covers the protocol and the deadline.
    assert {"ENC-20260220-0001", "24 horas úteis"} <= allowed_values(outcome.facts)


@pytest.mark.parametrize("reason", NON_COMPLAINT_REASONS)
def test_non_complaint_reasons_need_confirmation(
    service: ExportedService, history_dir: Path, reason: HandoffReason
) -> None:
    outcome = service.request(_request(reason=reason, order_id=7, summary="Quer a garantia."))
    assert outcome.status is HandoffOutcomeStatus.CONFIRMATION_REQUIRED
    assert outcome.protocol is None
    assert outcome.facts == ()
    assert outcome.offer_question == "Quer que eu encaminhe para a equipe?"
    assert outcome.return_notice is None
    assert outcome.registered is False
    assert not history_dir.exists()


def test_confirmation_is_ignored_for_complaints(service: ExportedService) -> None:
    outcome = service.request(_request(confirmed=True))
    assert outcome.status is HandoffOutcomeStatus.REGISTERED


def test_confirmed_warranty_is_registered(service: ExportedService, history_dir: Path) -> None:
    request = _request(
        reason=HandoffReason.WARRANTY,
        order_id=7,
        summary="Quer acionar a garantia do fabricante.",
        confirmed=True,
    )
    outcome = service.request(request)
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert outcome.protocol == "ENC-20260220-0001"
    rows = read_handoffs(history_dir)
    assert len(rows) == 1
    assert rows[0]["reason"] == "warranty"
    assert rows[0]["order_id"] == 7


def test_confirmation_needs_no_io_before_the_accept(tmp_path: Path) -> None:
    plain_file = tmp_path / "plain-file"
    plain_file.write_text("x", encoding="utf-8")
    broken = ExportedService(plain_file, FixedClock(START))
    outcome = broken.request(_request(reason=HandoffReason.OTHER))
    # Even with a history dir that cannot be written, the offer is made without touching it.
    assert outcome.status is HandoffOutcomeStatus.CONFIRMATION_REQUIRED


@pytest.mark.parametrize(
    ("contact", "expected"),
    [
        ("67 99789-0123", "(67) 99789-0123"),
        ("fulana.teste@exemplo.com", "fulana.teste@exemplo.com"),
        (None, None),
    ],
)
def test_contact_is_optional(
    service: ExportedService, history_dir: Path, contact: str | None, expected: str | None
) -> None:
    outcome = service.request(_request(contact=contact, order_id=None))
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert read_handoffs(history_dir)[0]["contact"] == expected
    assert outcome.contact_recorded is (expected is not None)
    assert outcome.ask_contact is (expected is None)


def test_invalid_contact_is_discarded_and_record_kept(
    service: ExportedService, history_dir: Path
) -> None:
    outcome = service.request(_request(contact="123.456.789-09"))
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert read_handoffs(history_dir)[0]["contact"] is None
    assert outcome.contact_recorded is False
    assert outcome.ask_contact is True
    assert "123.456.789-09" not in (history_dir / "handoffs.jsonl").read_text(encoding="utf-8")


def test_summary_is_sanitized_before_it_is_written(
    service: ExportedService, history_dir: Path
) -> None:
    service.request(_request(summary="Meu CPF é 123.456.789-09, ligue (67) 99789-0123."))
    summary = read_handoffs(history_dir)[0]["summary"]
    assert summary == "Meu CPF é [removido], ligue (67) *****-0123."


def test_duplicate_within_ten_minutes_reuses_protocol(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    service.request(_request())
    _at(clock, 10, 10, 0)
    outcome = service.request(_request(summary="Ainda sem resposta sobre o pedido 8."))
    assert outcome.status is HandoffOutcomeStatus.DUPLICATE
    assert outcome.protocol == "ENC-20260220-0001"
    assert outcome.registered is True
    assert _canonical(outcome.facts, FactKind.PROTOCOL) == ["ENC-20260220-0001"]
    assert _canonical(outcome.facts, FactKind.DEADLINE) == ["24 horas úteis"]
    assert outcome.return_notice == "retorno em até 24 horas úteis"
    assert len(read_handoffs(history_dir)) == 1


def test_after_ten_minutes_gets_new_protocol(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    service.request(_request())
    _at(clock, 10, 10, 1)
    outcome = service.request(_request())
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert outcome.protocol == "ENC-20260220-0002"
    assert len(read_handoffs(history_dir)) == 2


@pytest.mark.parametrize(
    "variation",
    [
        {"order_id": 9},
        {"reason": HandoffReason.WARRANTY, "confirmed": True},
        {"session_id": OTHER_SESSION},
        {"order_id": None},
    ],
    ids=["other-order", "other-reason", "other-session", "no-order"],
)
def test_different_session_reason_or_order_is_not_duplicate(
    service: ExportedService, history_dir: Path, clock: FixedClock, variation: dict[str, Any]
) -> None:
    service.request(_request())
    _at(clock, 10, 5)
    outcome = service.request(_request(**variation))
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert outcome.protocol == "ENC-20260220-0002"
    assert len(read_handoffs(history_dir)) == 2


def test_missing_order_matches_missing_order(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    service.request(_request(order_id=None))
    _at(clock, 10, 5)
    outcome = service.request(_request(order_id=None))
    assert outcome.status is HandoffOutcomeStatus.DUPLICATE
    assert len(read_handoffs(history_dir)) == 1


def test_duplicate_of_a_confirmed_reason_is_found_only_after_the_accept(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    accepted = _request(reason=HandoffReason.WARRANTY, order_id=7, confirmed=True)
    service.request(accepted)
    _at(clock, 10, 5)
    again = service.request(_request(reason=HandoffReason.WARRANTY, order_id=7))
    assert again.status is HandoffOutcomeStatus.CONFIRMATION_REQUIRED
    answered = service.request(accepted)
    assert answered.status is HandoffOutcomeStatus.DUPLICATE
    assert answered.protocol == "ENC-20260220-0001"


def test_duplicate_attaches_missing_contact(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    seed_handoffs(history_dir, [make_line(summary="Pedido 8 atrasou e ninguém avisou.")])
    _at(clock, 10, 5)
    outcome = service.request(_request(contact="fulana.teste@exemplo.com"))
    assert outcome.status is HandoffOutcomeStatus.DUPLICATE
    assert outcome.protocol == "ENC-20260220-0001"
    assert outcome.contact_recorded is True
    assert outcome.ask_contact is False
    rows = read_handoffs(history_dir)
    assert rows == [
        make_line(summary="Pedido 8 atrasou e ninguém avisou.", contact="fulana.teste@exemplo.com")
    ]


def test_duplicate_never_overwrites_existing_contact(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    seed_handoffs(history_dir, [make_line(contact="(67) 99789-0123")])
    _at(clock, 10, 5)
    outcome = service.request(_request(contact="outro@exemplo.com"))
    assert outcome.status is HandoffOutcomeStatus.DUPLICATE
    assert outcome.contact_recorded is True
    assert read_handoffs(history_dir)[0]["contact"] == "(67) 99789-0123"


def test_duplicate_with_invalid_contact_attaches_nothing(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    seed_handoffs(history_dir, [make_line()])
    _at(clock, 10, 5)
    outcome = service.request(_request(contact="123.456.789-09"))
    assert outcome.status is HandoffOutcomeStatus.DUPLICATE
    assert outcome.contact_recorded is False
    assert outcome.ask_contact is True
    assert read_handoffs(history_dir)[0]["contact"] is None


def test_duplicate_attach_failure_keeps_record_and_still_reports_duplicate(
    history_dir: Path, clock: FixedClock, log_output: io.StringIO
) -> None:
    before = seed_handoffs(history_dir, [make_line()])

    def failing_replace(source: Path, destination: Path) -> None:
        raise PermissionError("the file is open in another program")

    service = ExportedService(history_dir, clock, replace_file=failing_replace)
    _at(clock, 10, 5)
    outcome = service.request(_request(contact="fulana.teste@exemplo.com"))
    assert outcome.status is HandoffOutcomeStatus.DUPLICATE
    assert outcome.protocol == "ENC-20260220-0001"
    assert outcome.contact_recorded is False
    assert (history_dir / "handoffs.jsonl").read_bytes() == before
    assert " ERROR " in log_output.getvalue()


def test_protocol_sequence_per_day(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    seed_handoffs(
        history_dir,
        [
            make_line(
                protocol="ENC-20260219-0007",
                created_at="2026-02-19T16:00:00-04:00",
                session_id=OTHER_SESSION,
                reason="human_agent",
                order_id=None,
            ),
            make_line(protocol="ENC-20260220-0001", created_at="2026-02-20T09:00:00-04:00"),
            make_line(
                protocol="ENC-20260220-0002",
                created_at="2026-02-20T09:30:00-04:00",
                order_id=20,
            ),
        ],
    )
    _at(clock, 15)
    outcome = service.request(_request(order_id=None))
    assert outcome.protocol == "ENC-20260220-0003"
    assert [row["protocol"] for row in read_handoffs(history_dir)][:3] == [
        "ENC-20260219-0007",
        "ENC-20260220-0001",
        "ENC-20260220-0002",
    ]


def test_protocol_sequence_restarts_on_new_day(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    seed_handoffs(history_dir, [make_line(), make_line(protocol="ENC-20260220-0002", order_id=20)])
    clock.advance(timedelta(days=1) - timedelta(hours=1))  # 21/02 09:00
    outcome = service.request(_request(order_id=None))
    assert outcome.protocol == "ENC-20260221-0001"
    assert read_handoffs(history_dir)[-1]["created_at"] == "2026-02-21T09:00:00-04:00"


def test_protocol_uses_campo_grande_date(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    _at(clock, 23, 30)  # 03:30 of 21/02 in UTC
    outcome = service.request(_request(order_id=None))
    assert outcome.protocol == "ENC-20260220-0001"
    assert read_handoffs(history_dir)[0]["created_at"] == "2026-02-20T23:30:00-04:00"


def test_sequence_counts_protocols_cited_in_invalid_lines(
    service: ExportedService, history_dir: Path, clock: FixedClock
) -> None:
    content = seed_handoffs(history_dir, ['{"protocol": "ENC-20260220-0001", "reason": "refund"}'])
    _at(clock, 11)
    outcome = service.request(_request())
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert outcome.protocol == "ENC-20260220-0002"
    assert (history_dir / "handoffs.jsonl.broken-20260220T110000").read_bytes() == content
    assert [row["protocol"] for row in read_handoffs(history_dir)] == ["ENC-20260220-0002"]


def test_broken_file_recovery_warns_without_the_content(
    service: ExportedService, history_dir: Path, clock: FixedClock, log_output: io.StringIO
) -> None:
    seed_handoffs(
        history_dir, [make_line(summary="Pedido 5 chegou riscado."), '{"protocol": "ENC-2026']
    )
    _at(clock, 11)
    outcome = service.request(_request())
    assert outcome.protocol == "ENC-20260220-0002"
    logs = log_output.getvalue()
    assert " WARNING " in logs
    assert "handoffs.jsonl.broken-20260220T110000" in logs
    assert "Pedido 5 chegou riscado." not in logs


def test_daily_sequence_limit_is_a_write_failure(
    service: ExportedService, history_dir: Path
) -> None:
    content = seed_handoffs(history_dir, [make_line(protocol="ENC-20260220-9999")])
    outcome = service.request(_request(session_id=OTHER_SESSION))
    assert outcome.status is HandoffOutcomeStatus.FAILED
    assert outcome.protocol is None
    assert (history_dir / "handoffs.jsonl").read_bytes() == content


def test_concurrent_requests_get_distinct_protocols(
    service: ExportedService, history_dir: Path
) -> None:
    outcomes: list[Any] = []
    errors: list[BaseException] = []
    guard = threading.Lock()

    def ask(index: int) -> None:
        try:
            outcome = service.request(_request(session_id=f"thread{index:04d}"))
        except BaseException as error:  # noqa: BLE001 - reported to the main thread below
            errors.append(error)
            return
        with guard:
            outcomes.append(outcome)

    threads = [threading.Thread(target=ask, args=(index,)) for index in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert [outcome.status for outcome in outcomes] == [HandoffOutcomeStatus.REGISTERED] * 20
    assert {outcome.protocol for outcome in outcomes} == {
        f"ENC-20260220-{n:04d}" for n in range(1, 21)
    }
    assert len(read_handoffs(history_dir)) == 20


def test_write_failure_returns_fallback_without_protocol(
    tmp_path: Path, clock: FixedClock, log_output: io.StringIO
) -> None:
    plain_file = tmp_path / "plain-file"
    plain_file.write_text("x", encoding="utf-8")
    outcome = ExportedService(plain_file, clock).request(_request(summary="O pedido 8 atrasou."))
    assert outcome.status is HandoffOutcomeStatus.FAILED
    assert outcome.protocol is None
    assert outcome.return_notice is None
    assert outcome.registered is False
    assert len(outcome.facts) == 1
    assert outcome.facts[0].kind is FactKind.CONTACT
    assert outcome.facts[0].canonical == "(67) 3321-4500"
    assert outcome.failure_message == FAILURE_TEXT == FAILURE_MESSAGE
    assert outcome.ask_contact is False
    error_lines = [line for line in log_output.getvalue().splitlines() if " ERROR " in line]
    assert error_lines
    assert "HandoffStoreError" in error_lines[0]
    assert "FileExistsError" in error_lines[0]


def test_failed_atomic_replace_preserves_previous_file(
    history_dir: Path, clock: FixedClock
) -> None:
    before = seed_handoffs(history_dir, [make_line()])

    def failing_replace(source: Path, destination: Path) -> None:
        raise OSError("disk full")

    _at(clock, 11)
    service = ExportedService(history_dir, clock, replace_file=failing_replace)
    outcome = service.request(_request(session_id=OTHER_SESSION, order_id=5, summary="Riscado."))
    assert outcome.status is HandoffOutcomeStatus.FAILED
    assert outcome.protocol is None
    assert outcome.failure_message == FAILURE_TEXT
    assert (history_dir / "handoffs.jsonl").read_bytes() == before
    assert list(history_dir.glob("*.tmp")) == []


def test_lock_held_beyond_the_wait_is_a_write_failure(history_dir: Path, clock: FixedClock) -> None:
    before = seed_handoffs(history_dir, [make_line()])
    _at(clock, 11)
    service = ExportedService(history_dir, clock, lock_timeout_seconds=0.2)
    started = time.monotonic()
    with FileLock(str(history_dir / "handoffs.jsonl.lock")):
        outcome = service.request(_request(session_id=OTHER_SESSION, order_id=5))
    assert time.monotonic() - started < 2
    assert outcome.status is HandoffOutcomeStatus.FAILED
    assert outcome.failure_message == FAILURE_TEXT
    assert (history_dir / "handoffs.jsonl").read_bytes() == before


def test_logs_never_contain_summary_or_contact(
    service: ExportedService, log_output: io.StringIO
) -> None:
    service.request(
        _request(summary="Atendimento péssimo na entrega do pedido 8.", contact="67 99789-0123")
    )
    logs = log_output.getvalue()
    assert " INFO " in logs
    assert "complaint" in logs
    assert "Atendimento péssimo" not in logs
    assert "99789" not in logs
    assert "*****-0123" not in logs
    assert "(67) 99789-0123" not in logs


def test_logs_of_a_discarded_contact_and_a_failure_do_not_leak_it(
    tmp_path: Path, clock: FixedClock, log_output: io.StringIO
) -> None:
    plain_file = tmp_path / "plain-file"
    plain_file.write_text("x", encoding="utf-8")
    ExportedService(plain_file, clock).request(
        _request(summary="CPF 123.456.789-09 do cliente.", contact="4111 1111 1111 1111")
    )
    logs = log_output.getvalue()
    assert " WARNING " in logs
    assert "4111" not in logs
    assert "123.456.789-09" not in logs
    assert "CPF" not in logs


@pytest.mark.parametrize(
    "bad",
    [
        {"session_id": "abc"},
        {"order_id": 0},
        {"order_id": 1000000},
        {"reason": "refund"},
    ],
)
def test_invalid_request_is_rejected(history_dir: Path, bad: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        _request(**bad)
    assert not history_dir.exists()


def test_factory_uses_history_dir_from_settings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, clock: FixedClock
) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env_file=None)
    service = build_handoff_service(settings, clock)
    assert not (tmp_path / ".history").exists()  # nothing happens at construction
    outcome = service.request(_request())
    assert outcome.status is HandoffOutcomeStatus.REGISTERED
    assert len(read_handoffs(tmp_path / ".history")) == 1
    assert sorted(path.name for path in tmp_path.iterdir()) == [".history"]


def test_factory_follows_a_configured_history_dir(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, clock: FixedClock
) -> None:
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("HISTORY_DIR", str(tmp_path / "elsewhere"))
    service = build_handoff_service(load_settings(env_file=None), clock)
    service.request(_request())
    assert len(read_handoffs(tmp_path / "elsewhere")) == 1
