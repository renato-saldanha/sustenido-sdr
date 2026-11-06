"""Start-up check `Dados carregados` (F02 spec §5): load the CSVs once and count what was kept.

The composition root (`cli/check.py` now, the F12 `lifespan` later) calls `register_data_checks`
after the F01 checks are registered. The check imports the store only when it runs, so the
import of pandas stays out of the CLI start-up and out of the budget of the other checks.
"""

from __future__ import annotations

from sustenido_sdr.data.models import DataLoadError
from sustenido_sdr.startup import (
    StartupCheck,
    StartupContext,
    StartupError,
    register_check,
    registered_checks,
)

CHECK_NAME = "Dados carregados"
# Added to the F01 budgets by the registry; the whole start-up stays within the 30 s that
# .claude/rules/limites-criticos.md gives to data and indexes. The load measures well under 2 s.
DATA_LOAD_BUDGET_SECONDS = 5.0

_TABLE_WORDS = (
    ("products", "produto", "produtos"),
    ("categories", "categoria", "categorias"),
    ("promotions", "promoção", "promoções"),
    ("customers", "cliente", "clientes"),
    ("orders", "pedido", "pedidos"),
    ("order_items", "item de pedido", "itens de pedido"),
)


def quality_phrase(warning_count: int) -> str:
    """`sem avisos de qualidade`, `1 aviso de qualidade no log`, `6 avisos de qualidade no log`."""
    if warning_count == 0:
        return "sem avisos de qualidade"
    noun = "aviso" if warning_count == 1 else "avisos"
    return f"{warning_count} {noun} de qualidade no log"


def _count_phrase(count: int, singular: str, plural: str) -> str:
    return f"{count} {singular if count == 1 else plural}"


def _check_data_loaded(context: StartupContext) -> str:
    # Imported here: it brings pandas along, which costs seconds on a cold machine.
    from sustenido_sdr.data.store import get_data_store

    # Raised below, outside the `except`: the original error is not kept as cause or context.
    failure: StartupError | None = None
    try:
        store = get_data_store(context.settings)
    except DataLoadError as error:
        failure = StartupError(error.message)
    if failure is not None:
        raise failure
    counts = store.counts
    parts = [_count_phrase(counts[table], one, many) for table, one, many in _TABLE_WORDS]
    listed = f"{', '.join(parts[:-1])} e {parts[-1]}"
    return f"Dados carregados: {listed} ({quality_phrase(store.quality_report.warning_count)})"


def register_data_checks() -> None:
    """Append the data check once; calling it again changes nothing."""
    if any(check.name == CHECK_NAME for check in registered_checks()):
        return
    register_check(StartupCheck(CHECK_NAME, _check_data_loaded, DATA_LOAD_BUDGET_SECONDS))
