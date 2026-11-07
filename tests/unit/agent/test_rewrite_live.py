"""The one rewriting of the writer against the real Gemini API (Regra 2; F05 spec §5, Regeneração).

Marker `live`: needs `GOOGLE_API_KEY` and network, and is skipped with a notice without them. Each
sample hands the real writer a rejected draft and the violations that the real F09 validator found
in it, in one call with no history (a new context per sample, Regra 26); the rewritten draft must
pass the same validator with no violation. The negative control is the validator rejecting each
draft before the call. Only the chat model is called (no startup and no embeddings), and the meter
of the agent measurement stops the module above `MAX_LIVE_MODEL_CALLS`, the retries of the call
policy included (the cost ceiling). The facts are the GD20 of the PRD (§9 F06) and customer data is
synthetic (Regra 29). Nothing here prints the key or the replies.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Iterator
from dataclasses import dataclass
from decimal import Decimal

import pytest

from sustenido_sdr.agent.calls import ModelCallPolicy
from sustenido_sdr.agent.prompt import Topic, WriterBrief
from sustenido_sdr.agent.writer import WRITER_TEMPERATURE, MorganaWriter
from sustenido_sdr.config import load_settings
from sustenido_sdr.data.store import load_data_store
from sustenido_sdr.facts import Fact, FactKind
from sustenido_sdr.guardrails import Guardrails
from sustenido_sdr.providers import build_chat_model
from sustenido_sdr.router import Intent
from tests.conftest import DATA_DIR, REAL_GOOGLE_API_KEY
from tests.unit.agent.test_agent_live import (
    DEFAULT_MIN_INTERVAL_SECONDS,
    INTERVAL_VARIABLE,
    Meter,
    _count_calls,
)

pytestmark = pytest.mark.live

# Three samples, each one call plus up to two retries of the call policy.
MAX_LIVE_MODEL_CALLS = 9

_GD20 = "products.csv:95"
GD20_FACTS = (
    Fact(
        kind=FactKind.NAME, label="produto", value="Takamine GD20 Dreadnought Natural", source=_GD20
    ),
    Fact(kind=FactKind.STOCK, label="disponibilidade", value="disponível no momento", source=_GD20),
    Fact(kind=FactKind.PRICE, label="preço", value=Decimal("2199.00"), source=_GD20),
    Fact(kind=FactKind.PRICE, label="preço no PIX", value=Decimal("2089.05"), source=_GD20),
    Fact(kind=FactKind.PERCENT, label="desconto do PIX", value=Decimal("5"), source="manual §3"),
    Fact(kind=FactKind.INSTALLMENTS, label="parcelamento máximo sem juros", value=12, source=_GD20),
    Fact(kind=FactKind.PRICE, label="valor da parcela", value=Decimal("183.25"), source=_GD20),
)


@dataclass(frozen=True)
class Sample:
    message: str
    rejected_draft: str
    # The values that are not in the facts: the validator must reject them before the call and
    # the rewriting must drop them.
    wrong_values: tuple[str, ...]


SAMPLES = (
    Sample(
        "quanto custa o Takamine GD20?",
        "O Takamine GD20 Dreadnought Natural sai por R$ 2.099,00 e tá disponível no momento.",
        ("R$ 2.099,00",),
    ),
    Sample(
        "dá pra parcelar o Takamine GD20?",
        "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00 e dá pra parcelar em até 10x de "
        "R$ 219,90 sem juros.",
        ("10x", "R$ 219,90"),
    ),
    Sample(
        "faz um desconto no Takamine GD20?",
        "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00, e hoje eu faço 15% de desconto "
        "pra você.",
        ("15%",),
    ),
)


@dataclass(frozen=True)
class LiveRewrite:
    writer: MorganaWriter
    guardrails: Guardrails
    policy: ModelCallPolicy
    meter: Meter


@pytest.fixture(scope="module")
def live(tmp_path_factory: pytest.TempPathFactory) -> Iterator[LiveRewrite]:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("GOOGLE_API_KEY is not set: live rewrite tests skipped")
    root = tmp_path_factory.mktemp("rewrite-live")
    data_dir = root / "data"
    shutil.copytree(DATA_DIR, data_dir)
    settings = load_settings(
        env_file=None,
        llm_mode="gemini",
        google_api_key=REAL_GOOGLE_API_KEY,
        data_dir=data_dir,
        history_dir=root / "history",
    )
    meter = Meter(
        MAX_LIVE_MODEL_CALLS, float(os.environ.get(INTERVAL_VARIABLE, DEFAULT_MIN_INTERVAL_SECONDS))
    )
    with pytest.MonkeyPatch.context() as patch:
        _count_calls(patch, meter)
        yield LiveRewrite(
            writer=MorganaWriter(build_chat_model(settings, WRITER_TEMPERATURE)),
            guardrails=Guardrails(load_data_store(data_dir)),
            policy=ModelCallPolicy(),
            meter=meter,
        )


def _brief(message: str) -> WriterBrief:
    signals = {"outcome": "product", "offer_handoff": False}
    return WriterBrief(message, (Topic(Intent.PRODUCT, GD20_FACTS, signals),))


@pytest.mark.parametrize("sample", SAMPLES, ids=["price", "installments", "discount"])
def test_live_rewrite_drops_the_rejected_values(live: LiveRewrite, sample: Sample) -> None:
    validate = live.guardrails.validate
    violations = validate(
        sample.rejected_draft, facts=GD20_FACTS, customer_message=sample.message
    ).violations
    # Negative control: the validator rejects the draft for the values the sample planted.
    rejected = {violation.value for violation in violations}
    assert set(sample.wrong_values) <= rejected

    rewritten = live.policy.run(
        lambda: live.writer.redraft(_brief(sample.message), sample.rejected_draft, violations),
        deadline=live.policy.new_deadline(),
    )

    remaining = validate(rewritten, facts=GD20_FACTS, customer_message=sample.message).violations
    # Measurement, printed for the report: sizes and violations, never the texts.
    print(
        f"\n{len(violations)} violation(s) before, {len(remaining)} after; "
        f"{len(rewritten)} chars; {live.meter.calls} model calls so far"
    )
    assert remaining == ()
    assert all(value not in rewritten for value in sample.wrong_values)
    assert live.meter.calls <= MAX_LIVE_MODEL_CALLS
