"""The `Dados carregados` start-up check and the process-wide store (SVC-STARTUP-*)."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from sustenido_sdr import startup
from sustenido_sdr.config import Settings, load_settings
from sustenido_sdr.data.checks import (
    CHECK_NAME,
    DATA_LOAD_BUDGET_SECONDS,
    quality_phrase,
    register_data_checks,
)
from sustenido_sdr.data.store import get_data_store, record_source
from sustenido_sdr.startup import StartupError, registered_checks, run_startup_checks
from tests.conftest import run_cli
from tests.unit.data.helpers import drop_column, set_cell

CLOCK_LINE = "Relógio: 31/10/2026 10:00 (REFERENCE_DATE)"
DATA_LINE = (
    "Dados carregados: 65 produtos, 9 categorias, 25 promoções, 50 clientes, "
    "20 pedidos e 22 itens de pedido (6 avisos de qualidade no log)"
)
DONE_LINE = "Inicialização concluída."


@pytest.fixture(autouse=True)
def isolated_state(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Only the F01 checks are registered and no store is cached, in every test."""
    monkeypatch.setattr(startup, "_REGISTRY", list(startup._REGISTRY))
    get_data_store.cache_clear()
    yield
    get_data_store.cache_clear()


def settings_for(data_dir: Path) -> Settings:
    return load_settings(
        env_file=None, llm_mode="fake", reference_date="2026-10-31", data_dir=data_dir
    )


def test_registry_starts_with_the_f01_checks_only() -> None:
    assert CHECK_NAME not in [check.name for check in registered_checks()]


def test_data_check_line_after_f01_checks(data_dir: Path) -> None:
    register_data_checks()
    register_data_checks()
    lines = run_startup_checks(settings_for(data_dir))
    assert lines == [
        "Modo dos provedores: fake",
        "Chave do Gemini: não exigida no modo fake",
        "Rastreamento (Langfuse): desligado",
        "Dados: 6 arquivos CSV e o PDF de políticas encontrados",
        CLOCK_LINE,
        DATA_LINE,
        DONE_LINE,
    ]
    assert lines.count(DATA_LINE) == 1


def test_register_is_idempotent() -> None:
    before = len(registered_checks())
    register_data_checks()
    register_data_checks()
    names = [check.name for check in registered_checks()]
    assert len(names) == before + 1
    assert names.count(CHECK_NAME) == 1
    assert names[-1] == CHECK_NAME


def test_budget_is_added_to_the_registry_budget() -> None:
    before = sum(check.budget_seconds for check in registered_checks())
    register_data_checks()
    assert sum(check.budget_seconds for check in registered_checks()) == before + (
        DATA_LOAD_BUDGET_SECONDS
    )


def test_store_is_loaded_once_per_process(data_dir: Path) -> None:
    register_data_checks()
    settings = settings_for(data_dir)
    run_startup_checks(settings)
    loaded = get_data_store(settings)
    shutil.rmtree(data_dir)  # a second read would fail with a missing file
    assert get_data_store(settings) is loaded
    assert get_data_store(settings_for(data_dir)) is loaded


def test_different_folders_have_different_stores(data_dir: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    shutil.copytree(data_dir, other)
    first = get_data_store(settings_for(data_dir))
    second = get_data_store(settings_for(other))
    assert first is not second
    assert get_data_store(settings_for(other)) is second


def test_load_error_becomes_startup_error(data_dir: Path) -> None:
    drop_column(data_dir, "orders", "total_brl")
    register_data_checks()
    with pytest.raises(StartupError) as info:
        run_startup_checks(settings_for(data_dir))
    assert info.value.message == (
        "Arquivo de dados com formato inesperado: orders.csv. Confira o cabeçalho do arquivo."
    )
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


def test_invalid_specs_do_not_stop_the_start_up(data_dir: Path) -> None:
    set_cell(data_dir, "products", "product_id", 95, "specs", '{"top": ')
    register_data_checks()
    lines = run_startup_checks(settings_for(data_dir))
    assert lines[-2].endswith("(7 avisos de qualidade no log)")


@pytest.mark.parametrize(
    ("count", "expected"),
    [
        (0, "sem avisos de qualidade"),
        (1, "1 aviso de qualidade no log"),
        (6, "6 avisos de qualidade no log"),
    ],
)
def test_quality_count_wording(count: int, expected: str) -> None:
    assert quality_phrase(count) == expected


def test_record_source_names_the_csv_and_the_id() -> None:
    assert record_source("products", 95) == "products.csv:95"
    assert record_source("order_items", 3) == "order_items.csv:3"
    with pytest.raises(ValueError, match="unknown table"):
        record_source("customers_secret", 1)


def test_importing_the_cli_does_not_import_pandas(tmp_path: Path) -> None:
    script = "import sys; import sustenido_sdr.cli.check; print('pandas' in sys.modules)"
    result = run_cli(tmp_path, command=[sys.executable, "-c", script])
    assert result.stdout.strip() == "False"
