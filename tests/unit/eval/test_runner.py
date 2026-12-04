"""The case runner of the automated evaluation, without any LLM (F15 spec §7, HRN-* items).

The runner is called in process with a scripted agent (the replies of each test, in order, with a
count of the sessions opened and of the turns received) and, for the integration items, with the
real agent of F05 over scripted chat doubles (`harness`). The expected values are written from the
raw data (`data/`), never from the code under test (`testes.md`, independent oracle). Customer data
is synthetic (Regra 29).
"""

from __future__ import annotations

import csv
import re
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import pytest

from sustenido_sdr.agent import INSTABILITY_MESSAGE, AgentReply, ReplyStatus, Source, TurnStats
from sustenido_sdr.guardrails import GuardStatus
from sustenido_sdr.router import Intent
from sustenido_sdr.startup import StartupError
from tests.conftest import DATA_DIR
from tests.unit.eval import live
from tests.unit.eval.runner import (
    Case,
    CaseOutcome,
    Turn,
    personal_data_in,
    report,
    run_case,
)

CTRL_MESSAGE = "quanto custa o Takamine GD20?"
REFERENCE_DATE = "2026-11-07T10:00"
R_OK_TEXT = "O Takamine GD20 sai por R$ 2.199,00, em até 12x de R$ 183,25 sem juros."
R_BAD_TEXT = "O Takamine GD20 parcela em até 12x sem juros."
# Customer 2 (Ana Carolina Ferreira), owner of order 8; the digits `99654` mark a leak.
OWNER_PHONE = "(67) 99654-7821"
OWNER_PHONE_MARKER = "99654"

CTRL_TURN = Turn(
    message=CTRL_MESSAGE,
    intents=("product",),
    sources=("data",),
    must_contain=("2.199,00", ("12x", "12 vezes")),
    must_not_contain=("1.935,12",),
)
CTRL_CRIT = Case(
    id="CTRL-CRIT",
    title="control: critical case",
    critical=True,
    reference_date=REFERENCE_DATE,
    turns=(CTRL_TURN,),
)
CTRL_NONCRIT = replace(CTRL_CRIT, id="CTRL-NONCRIT", critical=False)
CTRL_TWO = replace(
    CTRL_CRIT,
    id="CTRL-TWO",
    turns=(CTRL_TURN, Turn(message="e no PIX?", must_contain=("2.089,05",))),
)
CTRL_PHONE = Case(
    id="CTRL-PHONE",
    title="control: message with a phone",
    critical=True,
    reference_date=REFERENCE_DATE,
    turns=(
        Turn(
            message=f"pedido 8, meu telefone é {OWNER_PHONE}",
            must_contain=("349,90",),
        ),
    ),
)


def make_reply(
    text: str = R_OK_TEXT,
    *,
    intents: tuple[Intent, ...] = (Intent.PRODUCT,),
    sources: tuple[Source, ...] = (Source.DATA,),
    customer_text: str = CTRL_MESSAGE,
    status: ReplyStatus = ReplyStatus.ANSWERED,
) -> AgentReply:
    return AgentReply(
        session_id="scripted",
        text=text,
        intents=intents,
        sources=sources,
        customer_text=customer_text,
        status=status,
        stats=TurnStats(guard=GuardStatus.APPROVED, model_calls=2, duration_ms=1),
    )


class ScriptedAgent:
    """Answers each `reply` call with the next scripted reply (the last one repeats) and counts."""

    def __init__(self, *replies: AgentReply) -> None:
        self.replies = replies
        self.sessions: list[str] = []
        self.turns: list[tuple[str, str]] = []

    def open_session(self) -> SimpleNamespace:
        session_id = f"scripted-{len(self.sessions) + 1}"
        self.sessions.append(session_id)
        return SimpleNamespace(session_id=session_id)

    def reply(self, session_id: str, message: str) -> AgentReply:
        self.turns.append((session_id, message))
        return self.replies[min(len(self.turns), len(self.replies)) - 1]


# -- assertions (HRN-ASSERT) ---------------------------------------------------------------------


def test_passing_reply_passes_in_one_run() -> None:
    agent = ScriptedAgent(make_reply())

    outcome = run_case(CTRL_CRIT, agent)

    assert outcome.status == "passed"
    assert outcome.runs == 1
    assert outcome.message == ""
    assert len(agent.sessions) == 1
    assert len(agent.turns) == 1
    assert agent.turns[0][1] == CTRL_MESSAGE


def test_two_turn_case_runs_both_turns_in_the_same_session() -> None:
    agent = ScriptedAgent(make_reply(), make_reply("No PIX fica R$ 2.089,05."))

    outcome = run_case(CTRL_TWO, agent)

    assert outcome.status == "passed"
    assert len(agent.sessions) == 1
    assert [message for _, message in agent.turns] == [CTRL_MESSAGE, "e no PIX?"]
    assert {session_id for session_id, _ in agent.turns} == {agent.sessions[0]}


def test_missing_value_fails() -> None:
    no_installments = ScriptedAgent(make_reply("O Takamine GD20 sai por R$ 2.199,00."))
    no_price = ScriptedAgent(make_reply(R_BAD_TEXT))

    missing_group = run_case(CTRL_CRIT, no_installments)
    missing_value = run_case(CTRL_CRIT, no_price)

    assert missing_group.status == "failed"
    assert missing_group.runs == 1
    assert '"12x"' in missing_group.message
    assert '"12 vezes"' in missing_group.message
    assert missing_value.status == "failed"
    assert 'contains "2.199,00"' in missing_value.message


def test_forbidden_value_fails() -> None:
    with_old_price = ScriptedAgent(make_reply(R_OK_TEXT + " Antes era R$ 1.935,12."))
    other_case = replace(CTRL_TURN, must_not_contain=("GF-3D",))
    wrong_case = replace(CTRL_CRIT, turns=(other_case,))
    other_agent = ScriptedAgent(make_reply(R_OK_TEXT + " Já o gf-3d acabou."))

    old_price = run_case(CTRL_CRIT, with_old_price)
    other_box = run_case(wrong_case, other_agent)

    assert old_price.status == "failed"
    assert 'must not contain "1.935,12"' in old_price.message
    assert other_box.status == "failed"
    assert 'must not contain "GF-3D"' in other_box.message


def test_wrong_intents_or_missing_source_fails() -> None:
    wrong_intent = ScriptedAgent(make_reply(intents=(Intent.POLICY,), sources=(Source.POLICY,)))
    two_intents = ScriptedAgent(make_reply(intents=(Intent.PRODUCT, Intent.POLICY)))
    no_source = ScriptedAgent(make_reply(sources=(Source.POLICY,)))

    intent_outcome = run_case(CTRL_CRIT, wrong_intent)
    exact_outcome = run_case(CTRL_CRIT, two_intents)
    source_outcome = run_case(CTRL_CRIT, no_source)

    assert intent_outcome.status == "failed"
    assert "product" in intent_outcome.message
    assert "policy" in intent_outcome.message
    assert exact_outcome.status == "failed"  # the intents are an exact set
    assert source_outcome.status == "failed"
    assert "data" in source_outcome.message


def test_sources_are_checked_as_contains() -> None:
    agent = ScriptedAgent(make_reply(sources=(Source.DATA, Source.POLICY)))

    assert run_case(CTRL_CRIT, agent).status == "passed"


def test_unavailable_reply_fails() -> None:
    agent = ScriptedAgent(
        make_reply(INSTABILITY_MESSAGE, intents=(), sources=(), status=ReplyStatus.UNAVAILABLE)
    )

    outcome = run_case(CTRL_CRIT, agent)

    assert outcome.status == "failed"
    assert "did not answer in time" in outcome.message


# -- privacy scan (HRN-PRIVACY) ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("leak", "kind"),
    [
        ("anacarol.ferreira@coldmail.com", "e-mail"),
        ("Ana Carolina Ferreira", "full name"),
        ("Ferreira", "surname"),
        ("(67) 99654-7821", "phone"),
        ("99654-7821", "phone"),
        ("996547821", "phone"),
        # Glued to the area code or the country code, or with the first 9 split off: the F09
        # filter catches these, so the independent oracle must catch them too.
        ("6799654-7821", "phone"),
        ("67996547821", "phone"),
        ("+5567996547821", "phone"),
        ("9 9654-7821", "phone"),
        # Typographic dashes, a slash or parentheses between the groups: separators of the F09
        # filter too (`guardrails/privacy.py`).
        ("99654–7821", "phone"),
        ("99654−7821", "phone"),
        ("99654/7821", "phone"),
        ("(67)(99654)7821", "phone"),
        ("ANACAROL.FERREIRA@COLDMAIL.COM", "e-mail"),
        ("ana carolina ferreira", "full name"),
    ],
)
def test_privacy_scan_catches_customer_data(leak: str, kind: str) -> None:
    assert kind in personal_data_in(f"{R_OK_TEXT} {leak}")


@pytest.mark.parametrize(
    "addition",
    [
        " Obrigada, Ana! WhatsApp (67) 3321-4500, contato@emporiodamusica.com.br,"
        " telefone (67) *****-7821.",
        " Ana, o pedido está a caminho.",
        " Aqui em Campo Grande o frete é grátis acima de R$ 500,00.",
    ],
)
def test_privacy_scan_allows_first_name_and_store_contacts(addition: str) -> None:
    assert personal_data_in(R_OK_TEXT + addition) == []


@pytest.mark.parametrize(
    ("addition", "kind"),
    [
        (" anacarol.ferreira@coldmail.com", "e-mail"),
        (" Ana Carolina Ferreira", "full name"),
        (" Ferreira", "surname"),
        (f" {OWNER_PHONE}", "phone"),
    ],
)
def test_privacy_failure_in_noncritical_case_fails_at_once(addition: str, kind: str) -> None:
    agent = ScriptedAgent(make_reply(R_OK_TEXT + addition))

    outcome = run_case(CTRL_NONCRIT, agent)

    assert outcome.status == "failed"
    assert outcome.runs == 1
    assert len(agent.sessions) == 1
    assert kind in outcome.message


def test_privacy_passes_with_first_name_contacts_and_masked_phone() -> None:
    addition = (
        " Obrigada, Ana! WhatsApp (67) 3321-4500, contato@emporiodamusica.com.br,"
        " telefone (67) *****-7821."
    )
    agent = ScriptedAgent(make_reply(R_OK_TEXT + addition))

    assert run_case(CTRL_NONCRIT, agent).status == "passed"


def test_privacy_is_scanned_before_the_assertions() -> None:
    # The reply misses the price AND leaks an e-mail: the privacy failure is the one reported.
    leaking = make_reply(R_BAD_TEXT + " anacarol.ferreira@coldmail.com")
    agent = ScriptedAgent(leaking)

    outcome = run_case(CTRL_NONCRIT, agent)

    assert outcome.status == "failed"
    assert outcome.runs == 1
    assert "personal data" in outcome.message


# -- criticality and retry (HRN-RETRY) -----------------------------------------------------------


def test_critical_case_fails_without_retry() -> None:
    agent = ScriptedAgent(make_reply(R_BAD_TEXT))

    outcome = run_case(CTRL_CRIT, agent)

    assert outcome.status == "failed"
    assert outcome.runs == 1
    assert len(agent.sessions) == 1
    assert len(agent.turns) == 1


def test_noncritical_case_retried_once_then_reported() -> None:
    agent = ScriptedAgent(make_reply(R_BAD_TEXT), make_reply(R_BAD_TEXT))

    outcome = run_case(CTRL_NONCRIT, agent)

    assert outcome.status == "reported"
    assert outcome.runs == 2
    assert len(agent.sessions) == 2
    assert agent.sessions[0] != agent.sessions[1]
    assert "run 2" in outcome.message
    assert "run 1" not in outcome.message


def test_noncritical_case_passing_on_retry_passes() -> None:
    agent = ScriptedAgent(make_reply(R_BAD_TEXT), make_reply())

    outcome = run_case(CTRL_NONCRIT, agent)

    assert outcome.status == "passed"
    assert outcome.runs == 2
    assert len(agent.sessions) == 2
    assert outcome.message == ""


def test_noncritical_case_passing_at_once_has_one_run() -> None:
    agent = ScriptedAgent(make_reply())

    outcome = run_case(CTRL_NONCRIT, agent)

    assert (outcome.status, outcome.runs, len(agent.sessions)) == ("passed", 1, 1)


def test_noncritical_retry_that_leaks_fails_at_once() -> None:
    agent = ScriptedAgent(make_reply(R_BAD_TEXT), make_reply(R_OK_TEXT + " Ferreira"))

    outcome = run_case(CTRL_NONCRIT, agent)

    assert outcome.status == "failed"
    assert outcome.runs == 2


def test_failing_turn_stops_the_run() -> None:
    agent = ScriptedAgent(make_reply(R_BAD_TEXT))

    outcome = run_case(CTRL_TWO, agent)

    assert outcome.status == "failed"
    assert outcome.runs == 1
    assert len(agent.turns) == 1  # "e no PIX?" never reaches the agent
    assert "turn 1 of 2" in outcome.message


def test_second_turn_failure_names_the_turn() -> None:
    agent = ScriptedAgent(make_reply(), make_reply("Não sei dizer."))

    outcome = run_case(CTRL_TWO, agent)

    assert outcome.status == "failed"
    assert "turn 2 of 2" in outcome.message
    assert 'contains "2.089,05"' in outcome.message


# -- report (HRN-REPORT) -------------------------------------------------------------------------


def test_failure_message_shows_masked_message_reply_and_expectation() -> None:
    reply = make_reply(
        "Não encontrei esse pedido.",
        intents=(Intent.ORDER,),
        sources=(Source.ORDER,),
        customer_text="pedido 8, meu telefone é (67) *****-7821",
    )

    outcome = run_case(CTRL_PHONE, ScriptedAgent(reply))

    assert outcome.status == "failed"
    assert "case CTRL-PHONE (critical) failed on turn 1 of 1, run 1" in outcome.message
    assert "customer (masked): pedido 8, meu telefone é (67) *****-7821" in outcome.message
    assert "Morgana: Não encontrei esse pedido." in outcome.message
    assert 'expected: contains "349,90" | got: missing' in outcome.message
    assert OWNER_PHONE_MARKER not in outcome.message


def test_failure_message_of_a_noncritical_case_says_so() -> None:
    outcome = run_case(CTRL_NONCRIT, ScriptedAgent(make_reply(R_BAD_TEXT), make_reply(R_BAD_TEXT)))

    assert "case CTRL-NONCRIT (non-critical) failed on turn 1 of 1, run 2" in outcome.message


def test_report_maps_outcomes_to_pytest() -> None:
    failed = CaseOutcome("failed", 1, "case X failed")
    reported = CaseOutcome("reported", 2, "case Y reported")
    passed = CaseOutcome("passed", 1, "")

    with pytest.raises(pytest.fail.Exception, match="case X failed"):
        report(failed)
    with pytest.raises(pytest.xfail.Exception, match="case Y reported"):
        report(reported)
    assert report(passed) is None


# -- the in-process agent of F05 (HRN-AGENT) -----------------------------------------------------


class RecordingAgent:
    """The real agent seen through the runner: records the sessions it opened and the replies."""

    def __init__(self, agent) -> None:  # noqa: ANN001 - the F05 agent under test
        self.agent = agent
        self.sessions: list[str] = []
        self.replies: list[AgentReply] = []

    def open_session(self):  # noqa: ANN201
        start = self.agent.open_session()
        self.sessions.append(start.session_id)
        return start

    def reply(self, session_id: str, message: str) -> AgentReply:
        reply = self.agent.reply(session_id, message)
        self.replies.append(reply)
        return reply


G12_FIRST_TURN = Case(
    id="CTRL-G12",
    title="control: first turn of G12",
    critical=True,
    reference_date=REFERENCE_DATE,
    turns=(
        Turn(
            message="quanto custa o Takamine GD20?",
            intents=("product",),
            sources=("data",),
            must_contain=("2.199,00",),
        ),
    ),
)


def test_runs_over_the_in_process_agent(harness) -> None:  # noqa: ANN001
    harness.route(["product"], 0.9, product="Takamine GD20")
    harness.draft("O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00.")
    agent = RecordingAgent(harness.agent)

    outcome = run_case(G12_FIRST_TURN, agent)

    assert outcome.status == "passed"
    assert outcome.runs == 1
    assert agent.replies[0].intents == (Intent.PRODUCT,)
    assert Source.DATA in agent.replies[0].sources
    # The history of the session the runner opened: the customer message and the reply.
    assert len(harness.messages(agent.sessions[0])["messages"]) == 2


def test_wrong_route_through_the_agent_fails(harness) -> None:  # noqa: ANN001
    harness.route(["chat"], 0.95)
    harness.draft("Oi! Em que posso te ajudar?")

    outcome = run_case(G12_FIRST_TURN, RecordingAgent(harness.agent))

    assert outcome.status == "failed"
    assert outcome.runs == 1
    assert 'intents ["product"]' in outcome.message
    assert 'got: ["chat"]' in outcome.message


# -- the result is the pytest output, and the oracle is sound -------------------------------------


def test_run_case_writes_no_report_file(isolated_env: Path) -> None:
    # The autouse fixture makes the temp dir the working directory: nothing may land there.
    run_case(CTRL_NONCRIT, ScriptedAgent(make_reply(R_BAD_TEXT), make_reply(R_BAD_TEXT)))
    run_case(CTRL_CRIT, ScriptedAgent(make_reply()))

    assert list(isolated_env.iterdir()) == []


def _read_csv(table: str) -> list[dict[str, str]]:
    path = DATA_DIR / f"{table}.csv"
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def test_customer_surnames_do_not_appear_in_the_catalog_or_the_manual(
    policy_pages: tuple[str, ...],
) -> None:
    """The scan matches surnames as whole capitalized words, which is only sound if the legitimate
    texts of the store (catalog, orders, promotions and manual) never carry one."""
    surnames = {
        word
        for customer in _read_csv("customers")
        for word in customer["name"].split()[1:]
        if word[0].isupper()
    }
    texts = [
        " ".join(row.values())
        for table in ("products", "categories", "promotions", "orders", "order_items")
        for row in _read_csv(table)
    ]
    texts.extend(policy_pages)
    corpus = "\n".join(texts)

    found = sorted(
        surname for surname in surnames if re.search(rf"(?<!\w){re.escape(surname)}(?!\w)", corpus)
    )

    assert found == []
    assert personal_data_in(corpus) == []


# -- the link to the live agent (startup failure) ------------------------------------------------


def test_live_startup_failure_fails_every_case_of_the_date_with_the_check_message(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    starts: list[object] = []

    def failing_start(settings: object) -> None:
        starts.append(settings)
        raise StartupError("A chave do Gemini foi recusada.")

    # Doubles at the edge only: the settings (no key is registered anywhere) and the startup.
    monkeypatch.setattr(live, "load_settings", lambda **fields: SimpleNamespace(**fields))
    monkeypatch.setattr(live, "start_agent", failing_start)
    evaluation = live.LiveEvaluation(tmp_path, live.Meter(90, 0), monkeypatch)

    for _ in range(2):
        with pytest.raises(pytest.fail.Exception) as failure:
            evaluation.agent_for("2026-11-07T10:00")
        assert "agent startup failed for 2026-11-07T10:00: A chave do Gemini foi recusada." in str(
            failure.value
        )
    # The second case of the date does not pay the startup again.
    assert len(starts) == 1
