"""The checks of the live measurement, proven offline (Regra 26: negative control).

The live module cannot run without a key, so what it asserts about a reply is tried here on replies
written by hand: the bad ones must be caught and the good ones must pass. The meter that holds the
cost ceiling is tried here too.
"""

from __future__ import annotations

import pytest

from tests.unit.agent.test_agent_live import (
    CallCeilingExceeded,
    Meter,
    formal_address,
    longest_list_run,
    markdown_beyond_bold,
)

SIX_ITEMS = "\n".join(f"- violão {number}" for number in range(6))
FIVE_ITEMS = "\n".join(f"{number}. violão" for number in range(1, 6))


def test_a_list_of_six_items_is_caught_and_five_pass() -> None:
    assert longest_list_run(f"Tenho estas opções:\n{SIX_ITEMS}\nQual te interessa?") == 6
    assert longest_list_run(f"Tenho estas opções:\n{FIVE_ITEMS}\nQual te interessa?") == 5


def test_two_short_lists_are_not_one_long_run() -> None:
    text = "- a\n- b\n- c\ntexto no meio\n- d\n- e\n- f"

    assert longest_list_run(text) == 3


def test_a_list_inside_the_sentence_is_not_counted() -> None:
    assert longest_list_run("Tenho violão, ukulele, guitarra, baixo, teclado e bateria.") == 0


@pytest.mark.parametrize(
    "text",
    [
        "O preço é **R$ 2.199,00**.",
        "O preço é __R$ 2.199,00__.",
        "Use `GD20` no pedido.",
        "Veja [aqui](https://exemplo.com).",
        "# Preço\nR$ 2.199,00",
        "* violão\n* ukulele",
    ],
)
def test_markdown_beyond_bold_is_caught(text: str) -> None:
    assert markdown_beyond_bold(text) != []


def test_simple_bold_is_not_markdown_beyond_bold() -> None:
    assert markdown_beyond_bold("Seu pedido está *enviado*, com entrega em 28/02/2026.") == []
    assert markdown_beyond_bold("*Atenção:* confira o número.") == []


def test_formal_address_is_caught_without_regard_to_case() -> None:
    assert formal_address("Prezado cliente, o senhor quer ver?") == ["prezado", "senhor"]
    assert formal_address("Oi! Quer ver o GD20?") == []


def test_the_meter_stops_the_call_above_the_ceiling() -> None:
    meter = Meter(ceiling=3, min_interval=0.0)
    for _ in range(3):
        meter.tick()

    with pytest.raises(CallCeilingExceeded):
        meter.tick()

    assert meter.calls == 4
    with pytest.raises(CallCeilingExceeded):
        meter.raise_if_exceeded()


def test_the_meter_does_not_wait_when_the_interval_is_zero() -> None:
    meter = Meter(ceiling=10, min_interval=0.0)

    for _ in range(10):
        meter.tick()

    assert meter.calls == 10
