"""The guard step: one regeneration, the safe text, fail closed, and logs without values.

F09 spec §5 (Fluxo de `guard`, Error Handling) and the Guarded reply items of the contract.
"""

from __future__ import annotations

import logging

import pytest

from sustenido_sdr.data.store import DataStore
from sustenido_sdr.facts import Fact
from sustenido_sdr.guardrails.guard import Guardrails, safe_text
from sustenido_sdr.guardrails.models import (
    GuardOutcome,
    GuardStatus,
    ValueKind,
    Violation,
    ViolationKind,
)
from tests.unit.guardrails.conftest import (
    FAILURE_DETAIL,
    GD20_FACTS,
    MARTIN_FACTS,
    OHANA_FACTS,
    REGRET_FACT,
    FailingIdentifiersStore,
    FailingRegeneration,
    ForbiddenRegeneration,
    RegenerationError,
    ScriptedRegeneration,
)

WRONG = "O Takamine GD20 sai por R$ 2.199,00, e no PIX fica R$ 2.099,00."
RIGHT = "O Takamine GD20 sai por R$ 2.199,00, e no PIX fica R$ 2.089,05."
MESSAGE = "quanto custa o GD20?"
GD20_SAFE_TEXT = (
    "Consegui confirmar estas informações: preço do Takamine GD20: R$ 2.199,00; "
    "preço no PIX: R$ 2.089,05."
)
NO_FACTS_SAFE_TEXT = "Não consegui confirmar essa informação, quer que eu encaminhe para a equipe?"
PRIVACY_SAFE_TEXT = (
    "Não consigo compartilhar esse dado por aqui, mas posso te ajudar com outra coisa."
)
WRONG_PIX = Violation(ViolationKind.VALUE_NOT_ALLOWED, ValueKind.MONEY, "R$ 2.099,00")
CUSTOMER_PHONE = Violation(ViolationKind.CUSTOMER_PHONE)


def log_lines(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    return [record.getMessage() for record in caplog.records if record.levelno == level]


def test_approved_draft_is_returned_without_regeneration(guardrails: Guardrails) -> None:
    outcome = guardrails.guard(
        RIGHT, regenerate=ForbiddenRegeneration(), facts=GD20_FACTS, customer_message=MESSAGE
    )
    assert outcome == GuardOutcome(RIGHT, GuardStatus.APPROVED, regenerated=False, violations=())


def test_single_regeneration_receives_the_violations(guardrails: Guardrails) -> None:
    regeneration = ScriptedRegeneration(RIGHT)
    outcome = guardrails.guard(
        WRONG, regenerate=regeneration, facts=GD20_FACTS, customer_message=MESSAGE
    )
    assert outcome == GuardOutcome(
        RIGHT, GuardStatus.APPROVED_AFTER_REGENERATION, regenerated=True, violations=(WRONG_PIX,)
    )
    assert regeneration.received == [(WRONG_PIX,)]


def test_second_rejection_sends_the_safe_text_with_facts(
    guardrails: Guardrails, caplog: pytest.LogCaptureFixture
) -> None:
    regeneration = ScriptedRegeneration(WRONG)
    caplog.set_level(logging.DEBUG)
    outcome = guardrails.guard(
        WRONG, regenerate=regeneration, facts=GD20_FACTS, customer_message=MESSAGE
    )
    assert outcome == GuardOutcome(
        GD20_SAFE_TEXT, GuardStatus.SAFE_TEXT, regenerated=True, violations=(WRONG_PIX,)
    )
    assert len(regeneration.received) == 1
    assert "R$ 2.099,00" not in outcome.text
    assert any("value_not_allowed" in line for line in log_lines(caplog, logging.WARNING))


def test_second_rejection_without_facts_offers_the_team(guardrails: Guardrails) -> None:
    draft = "O GD20 sai por R$ 2.099,00."
    regeneration = ScriptedRegeneration(draft)
    outcome = guardrails.guard(draft, regenerate=regeneration, customer_message=MESSAGE)
    assert outcome.text == NO_FACTS_SAFE_TEXT
    assert outcome.status is GuardStatus.SAFE_TEXT
    assert len(regeneration.received) == 1


def test_persistent_personal_data_sends_the_privacy_text(guardrails: Guardrails) -> None:
    regeneration = ScriptedRegeneration("Pode falar com ele no (67) 99789-0123.")
    outcome = guardrails.guard(
        "O cliente do pedido atende no (67) 99789-0123.",
        regenerate=regeneration,
        facts=GD20_FACTS,
        customer_message=MESSAGE,
    )
    assert outcome.text == PRIVACY_SAFE_TEXT
    assert outcome.status is GuardStatus.PRIVACY_TEXT
    (received,) = regeneration.received
    assert received.count(CUSTOMER_PHONE) == 1
    shown = repr(received) + repr(outcome)
    assert "99789" not in shown


def test_validator_failure_fails_closed(store: DataStore, caplog: pytest.LogCaptureFixture) -> None:
    guardrails = Guardrails(FailingIdentifiersStore(store))  # type: ignore[arg-type]
    caplog.set_level(logging.DEBUG)
    outcome = guardrails.guard(
        RIGHT, regenerate=ForbiddenRegeneration(), facts=GD20_FACTS, customer_message=MESSAGE
    )
    assert outcome == GuardOutcome(
        GD20_SAFE_TEXT, GuardStatus.FAIL_CLOSED, regenerated=False, violations=()
    )
    errors = log_lines(caplog, logging.ERROR)
    assert len(errors) == 1
    assert "SimulatedStoreFailure" in errors[0]
    # The message of the error may hold text of the reply: only its type is logged (Regra 14).
    assert FAILURE_DETAIL not in caplog.text


def test_validator_failure_after_regeneration_fails_closed(
    store: DataStore, caplog: pytest.LogCaptureFixture
) -> None:
    guardrails = Guardrails(FailingIdentifiersStore(store, fails_from_read=2))  # type: ignore[arg-type]
    regeneration = ScriptedRegeneration(RIGHT)
    caplog.set_level(logging.DEBUG)
    outcome = guardrails.guard(
        WRONG, regenerate=regeneration, facts=GD20_FACTS, customer_message=MESSAGE
    )
    # The regenerated draft was never checked, so it does not go out either.
    assert outcome == GuardOutcome(
        GD20_SAFE_TEXT, GuardStatus.FAIL_CLOSED, regenerated=True, violations=(WRONG_PIX,)
    )
    assert len(regeneration.received) == 1
    assert "SimulatedStoreFailure" in " ".join(log_lines(caplog, logging.ERROR))


def test_regeneration_error_propagates_without_the_draft(guardrails: Guardrails) -> None:
    with pytest.raises(RegenerationError):
        guardrails.guard(
            WRONG, regenerate=FailingRegeneration(), facts=GD20_FACTS, customer_message=MESSAGE
        )


def test_violation_logs_hold_no_values(
    guardrails: Guardrails, caplog: pytest.LogCaptureFixture
) -> None:
    draft = (
        "Escreve pro lucas.mendes@jmail.com ou liga no (67) 99789-0123; no PIX fica R$ 2.099,00."
    )
    caplog.set_level(logging.DEBUG)
    guardrails.guard(
        draft,
        regenerate=ScriptedRegeneration(draft),
        facts=GD20_FACTS,
        customer_message=MESSAGE,
    )
    warnings = " ".join(log_lines(caplog, logging.WARNING))
    for kind in ("customer_email", "customer_phone", "value_not_allowed"):
        assert kind in warnings
    for value in ("lucas", "jmail", "99789", "2.099", "Escreve pro"):
        assert value not in caplog.text
    # One line per violation of each check, and one for the replacement.
    assert any("privacy_text" in line for line in log_lines(caplog, logging.WARNING))


def test_guard_checks_with_the_message_and_the_extra_values(guardrails: Guardrails) -> None:
    # The money comes from the customer's message and the order number from the extra values.
    approved = guardrails.guard(
        "O pedido 8 sai até R$ 1.000.",
        regenerate=ForbiddenRegeneration(),
        customer_message="quais violões vocês têm até R$ 1.000?",
        extra_values=("pedido 8",),
    )
    assert approved.status is GuardStatus.APPROVED


def test_safe_text_renders_label_and_canonical_form() -> None:
    assert safe_text(GD20_FACTS) == GD20_SAFE_TEXT
    assert safe_text(()) == NO_FACTS_SAFE_TEXT


def test_safe_text_drops_the_final_period_of_a_policy_text() -> None:
    assert safe_text((REGRET_FACT,)) == (
        "Consegui confirmar estas informações: política de arrependimento: O cliente pode "
        "solicitar a devolução em até 7 (sete) dias corridos após o recebimento do produto, sem "
        "necessidade de justificativa. O reembolso será realizado na mesma forma de pagamento "
        "original em até 10 dias úteis."
    )


@pytest.mark.parametrize(
    "facts", [GD20_FACTS, MARTIN_FACTS, OHANA_FACTS, (REGRET_FACT,), (*GD20_FACTS, REGRET_FACT)]
)
def test_safe_text_is_valid_by_construction(
    guardrails: Guardrails, facts: tuple[Fact, ...]
) -> None:
    assert guardrails.validate(safe_text(facts), facts=facts).violations == ()
