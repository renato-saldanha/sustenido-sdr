"""The start of the agent: the startup checks, the product index and the components (F05 spec §5).

`start_agent` registers the checks of F02, F03 and F06 once per process (the registry refuses a
repeated name), so every test here isolates the registry and the process cache of the store.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from sustenido_sdr import startup
from sustenido_sdr.agent import Agent
from sustenido_sdr.agent.assembly import start_agent
from sustenido_sdr.config import Settings, load_settings
from sustenido_sdr.startup import StartupError
from tests.conftest import DATA_DIR

ORDERS_CSV = "desafio_tecnico_ai_eng - orders.csv"
DATA_MISSING_MESSAGE = (
    "Arquivo de dados não encontrado ou ilegível: desafio_tecnico_ai_eng - orders.csv. "
    "Confira se o arquivo está na pasta de dados."
)
INTRODUCTION_START = "Oi! Eu sou a Morgana, assistente virtual da Empório da Música."


def fake_settings(data_dir: Path, history_dir: Path) -> Settings:
    return load_settings(
        env_file=None,
        llm_mode="fake",
        data_dir=data_dir,
        history_dir=history_dir,
        reference_date="2026-11-07T10:00",
    )


@pytest.fixture
def history_dir(tmp_path: Path) -> Path:
    path = tmp_path / "history"
    path.mkdir()
    return path


def test_start_agent_registers_catalog_check_and_answers(
    data_dir_copy: Path,
    history_dir: Path,
    isolated_startup: None,
    network_attempts: list[tuple[object, ...]],
) -> None:
    lines: list[str] = []

    agent = start_agent(fake_settings(data_dir_copy, history_dir), on_result=lines.append)

    expected_starts = (
        "Dados carregados",
        "Manual de políticas",
        "Índice de políticas",
        "Índice de produtos: 65 produtos, em memória",
    )
    positions = [
        next(index for index, line in enumerate(lines) if line.startswith(start))
        for start in expected_starts
    ]
    assert positions == sorted(positions)
    assert lines[-1] == "Inicialização concluída."
    assert isinstance(agent, Agent)
    session_id = agent.open_session().session_id
    reply = agent.reply(session_id, "oi")
    assert reply.text.startswith(INTRODUCTION_START)
    assert network_attempts == []


def test_the_catalog_of_the_agent_uses_the_index_the_check_built(
    data_dir_copy: Path, history_dir: Path, isolated_startup: None
) -> None:
    agent = start_agent(fake_settings(data_dir_copy, history_dir))

    index = agent._c.catalog._index  # noqa: SLF001 - the point of the test is the wiring
    assert len(index) == 65


def test_the_agent_answers_a_product_question_from_the_real_data(
    data_dir_copy: Path, history_dir: Path, isolated_startup: None
) -> None:
    """The whole chain over the F01 doubles: the router falls back to a clarification, because
    the fake chat model never answers in the router's JSON, and nothing breaks."""
    agent = start_agent(fake_settings(data_dir_copy, history_dir))
    session_id = agent.open_session().session_id

    reply = agent.reply(session_id, "quanto custa o Takamine GD20?")

    assert reply.text.startswith(INTRODUCTION_START)
    assert reply.status.value == "answered"


def test_start_agent_failure_raises_startup_error(
    tmp_path: Path, history_dir: Path, isolated_startup: None
) -> None:
    broken = tmp_path / "broken-data"
    shutil.copytree(DATA_DIR, broken)
    (broken / ORDERS_CSV).unlink()

    with pytest.raises(StartupError) as raised:
        start_agent(fake_settings(broken, history_dir))

    assert raised.value.message == DATA_MISSING_MESSAGE
    assert list(history_dir.iterdir()) == []


def test_the_checks_are_registered_after_the_ones_of_f01(
    data_dir_copy: Path, history_dir: Path, isolated_startup: None
) -> None:
    start_agent(fake_settings(data_dir_copy, history_dir))

    names = [check.name for check in startup.registered_checks()]
    assert names[5:] == [
        "Dados carregados",
        "Manual de políticas",
        "Índice de políticas",
        "Índice de produtos",
    ]


def test_start_agent_builds_nothing_on_disk(
    data_dir_copy: Path, history_dir: Path, isolated_startup: None
) -> None:
    start_agent(fake_settings(data_dir_copy, history_dir))

    assert list(history_dir.iterdir()) == []
