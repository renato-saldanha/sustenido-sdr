"""Facts of each level, straight from the F02 records (F07 spec §6, "Fatos por nível").

Red zone (Regras 7 and 8): level 1 is only the status and the estimated delivery; level 2 adds the
items, the total from `total_brl`, the payment, the tracking with the manual's reminder, the notes
and only the owner's first name.
"""

from __future__ import annotations

import dataclasses

from sustenido_sdr.data.store import DataStore
from sustenido_sdr.facts import Fact
from sustenido_sdr.orders.levels import level_1_facts, level_2_facts
from tests.unit.data.helpers import Row
from tests.unit.orders.conftest import ORDER_IDS, order_of

TRACKING_REMINDER = (
    "O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog."
)


def view(facts: tuple[Fact, ...]) -> list[tuple[str, str, str, str]]:
    """Kind, canonical form, label and source of each fact, in order."""
    return [(fact.kind.value, fact.canonical, fact.label, fact.source) for fact in facts]


def texts_of(facts: tuple[Fact, ...]) -> list[str]:
    return [text for fact in facts for text in (fact.canonical, fact.label, fact.source)]


def level_2_of(data_store: DataStore, order_id: int) -> tuple[Fact, ...]:
    return level_2_facts(order_of(data_store, order_id), data_store.order_owner(order_id))


def test_level_1_of_order_8_is_status_and_estimated_delivery(data_store: DataStore) -> None:
    assert view(level_1_facts(order_of(data_store, 8))) == [
        ("order_status", "enviado", "status do pedido", "orders.csv:8"),
        ("date", "28/02/2026", "previsão de entrega", "orders.csv:8"),
    ]


def test_level_1_of_order_9_is_only_the_status(data_store: DataStore) -> None:
    assert view(level_1_facts(order_of(data_store, 9))) == [
        ("order_status", "confirmado", "status do pedido", "orders.csv:9"),
    ]


def test_level_1_of_order_17_has_no_cancellation_reason(
    data_store: DataStore, raw_orders: dict[int, Row]
) -> None:
    facts = level_1_facts(order_of(data_store, 17))
    assert view(facts) == [("order_status", "cancelado", "status do pedido", "orders.csv:17")]
    notes = raw_orders[17]["notes"]
    assert notes
    assert not any(notes in text for text in texts_of(facts))


def test_level_2_of_order_8_matches_the_prd_example(data_store: DataStore) -> None:
    assert view(level_2_of(data_store, 8)) == [
        ("order_status", "enviado", "status do pedido", "orders.csv:8"),
        ("date", "28/02/2026", "previsão de entrega", "orders.csv:8"),
        ("name", "Kala KA-C Concert Mogno × 1", "item do pedido", "order_items.csv:8"),
        ("price", "R$ 349,90", "total do pedido", "orders.csv:8"),
        ("name", "débito", "forma de pagamento", "orders.csv:8"),
        ("tracking", "BRJL5544332BR", "código de rastreio", "orders.csv:8"),
        ("policy", TRACKING_REMINDER, "onde acompanhar o rastreio", "manual §5.3"),
        ("name", "Ana", "primeiro nome do cliente", "customers.csv:2"),
    ]


def test_level_2_of_order_20_has_total_and_cancellation_reason(data_store: DataStore) -> None:
    facts = level_2_of(data_store, 20)
    by_label = {label: canonical for _, canonical, label, _ in view(facts)}
    assert by_label["total do pedido"] == "R$ 1.400,00"
    assert by_label["motivo do cancelamento"] == (
        "Endereço de entrega inválido informado pelo cliente"
    )
    assert [c for _, c, label, _ in view(facts) if label == "item do pedido"] == [
        "Shelby SGD-195E Elétrico Aço Sunburst × 1",
        "Giannini GN-15 Nylon Cedr Natural × 1",
    ]
    assert not [fact for fact in facts if fact.kind.value in ("tracking", "policy")]


def test_level_2_of_order_3_total_is_not_recomputed(data_store: DataStore) -> None:
    facts = level_2_of(data_store, 3)
    totals = [c for _, c, label, _ in view(facts) if label == "total do pedido"]
    assert totals == ["R$ 3.450,00"]
    # The items at today's prices would sum to R$ 3.498,00 (Regra 7).
    assert not any("3.498" in text for text in texts_of(facts))
    assert [c for kind, c, _, _ in view(facts) if kind == "tracking"] == ["BRDZ4561230BR"]


def test_tracking_only_for_shipped_and_delivered(
    data_store: DataStore, raw_orders: dict[int, Row]
) -> None:
    for order_id in ORDER_IDS:
        row = raw_orders[order_id]
        tracked = row["status"] in ("shipped", "delivered") and row["tracking_code"] != ""
        facts = view(level_2_of(data_store, order_id))
        tracking = [canonical for kind, canonical, _, _ in facts if kind == "tracking"]
        reminders = [
            (canonical, source) for kind, canonical, _, source in facts if kind == "policy"
        ]
        assert tracking == ([row["tracking_code"]] if tracked else []), f"order {order_id}"
        assert reminders == ([(TRACKING_REMINDER, "manual §5.3")] if tracked else []), (
            f"order {order_id}"
        )


def test_item_fact_is_name_times_quantity(data_store: DataStore) -> None:
    items = [fact for fact in level_2_of(data_store, 3) if fact.label == "item do pedido"]
    assert view(tuple(items)) == [
        ("name", "Kala KA-ABP-CTG Barítono Cedar × 2", "item do pedido", "order_items.csv:3"),
    ]


def test_level_1_never_cites_customers_or_items(data_store: DataStore) -> None:
    for order_id in ORDER_IDS:
        sources = {fact.source for fact in level_1_facts(order_of(data_store, order_id))}
        assert sources == {f"orders.csv:{order_id}"}, f"order {order_id}"


def test_notes_label_depends_on_status(data_store: DataStore) -> None:
    cancelled = [f for f in level_2_of(data_store, 20) if f.canonical.startswith("Endereço")]
    assert [fact.label for fact in cancelled] == ["motivo do cancelamento"]
    delivered = dataclasses.replace(order_of(data_store, 1), notes="Entregue na portaria")
    noted = [f for f in level_2_facts(delivered, None) if f.canonical == "Entregue na portaria"]
    assert [(fact.kind.value, fact.label) for fact in noted] == [
        ("order_status", "observação do pedido"),
    ]
