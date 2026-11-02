"""Facts of each level of the order lookup (F07 spec §6, "Fatos por nível").

Red zone (Regras 7 and 8). Pure functions over the F02 records: level 1 is the status and the
estimated delivery, nothing else and nothing about the customer; level 2 adds the items, the total
from `total_brl` (never recomputed), the payment, the tracking with the manual's reminder, the
notes and the owner's first name. No fact, at any level, carries the full name, surname, e-mail,
phone or city of a customer: the F02 records do not even have them.
"""

from __future__ import annotations

from sustenido_sdr.data.models import Order, OrderOwner, OrderStatus
from sustenido_sdr.data.store import record_source
from sustenido_sdr.facts import Fact, FactKind

TRACKED_STATUSES = frozenset({OrderStatus.SHIPPED, OrderStatus.DELIVERED})
# Manual v2.1 §5.3, word for word: F07 does not depend on the policy index (F03).
TRACKING_REMINDER = (
    "O rastreamento pode ser consultado diretamente no site dos Correios ou da Jadlog."
)
TRACKING_REMINDER_SOURCE = "manual §5.3"
# PRD §9 F07 writes the item as "Kala KA-C × 1".
ITEM_QUANTITY_SEPARATOR = " × "

STATUS_LABEL = "status do pedido"
ESTIMATED_DELIVERY_LABEL = "previsão de entrega"
ITEM_LABEL = "item do pedido"
TOTAL_LABEL = "total do pedido"
PAYMENT_LABEL = "forma de pagamento"
TRACKING_LABEL = "código de rastreio"
TRACKING_REMINDER_LABEL = "onde acompanhar o rastreio"
CANCELLATION_REASON_LABEL = "motivo do cancelamento"
ORDER_NOTE_LABEL = "observação do pedido"
FIRST_NAME_LABEL = "primeiro nome do cliente"


def level_1_facts(order: Order) -> tuple[Fact, ...]:
    """The status in Portuguese and, when the data has it, the estimated delivery."""
    source = record_source("orders", order.order_id)
    facts = [
        Fact(
            kind=FactKind.ORDER_STATUS, value=order.status_label, label=STATUS_LABEL, source=source
        )
    ]
    if order.estimated_delivery is not None:
        facts.append(
            Fact(
                kind=FactKind.DATE,
                value=order.estimated_delivery,
                label=ESTIMATED_DELIVERY_LABEL,
                source=source,
            )
        )
    return tuple(facts)


def level_2_facts(order: Order, owner: OrderOwner | None) -> tuple[Fact, ...]:
    """The level 1 facts plus the details, in the order of the spec's table."""
    source = record_source("orders", order.order_id)
    facts = list(level_1_facts(order))
    items_source = record_source("order_items", order.order_id)
    for item in order.items:
        # A broken product reference keeps the line without a name (F02): no name is invented.
        if item.product_name is None:
            continue
        facts.append(
            Fact(
                kind=FactKind.NAME,
                value=f"{item.product_name}{ITEM_QUANTITY_SEPARATOR}{item.quantity}",
                label=ITEM_LABEL,
                source=items_source,
            )
        )
    facts.append(Fact(kind=FactKind.PRICE, value=order.total, label=TOTAL_LABEL, source=source))
    # An unknown payment method has no label (F02): without the fact, Morgana does not say it.
    if order.payment_label:
        facts.append(
            Fact(kind=FactKind.NAME, value=order.payment_label, label=PAYMENT_LABEL, source=source)
        )
    if order.status in TRACKED_STATUSES and order.tracking_code:
        facts.append(
            Fact(
                kind=FactKind.TRACKING,
                value=order.tracking_code,
                label=TRACKING_LABEL,
                source=source,
            )
        )
        facts.append(
            Fact(
                kind=FactKind.POLICY,
                value=TRACKING_REMINDER,
                label=TRACKING_REMINDER_LABEL,
                source=TRACKING_REMINDER_SOURCE,
            )
        )
    if order.notes:
        label = (
            CANCELLATION_REASON_LABEL if order.status is OrderStatus.CANCELLED else ORDER_NOTE_LABEL
        )
        facts.append(
            Fact(kind=FactKind.ORDER_STATUS, value=order.notes, label=label, source=source)
        )
    if owner is not None:
        facts.append(
            Fact(
                kind=FactKind.NAME,
                value=owner.first_name,
                label=FIRST_NAME_LABEL,
                source=record_source("customers", owner.customer_id),
            )
        )
    return tuple(facts)
