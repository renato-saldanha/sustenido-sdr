"""The `product` intent handler (F06 spec §5, §6): catalog facts for the F05 fact block.

Every value comes from the exact query of F02 (Regra 1); the handler never writes text to the
customer. The availability is F02's (`Product.availability`), and the stock is only compared with
the quantity asked, never shown (Regra 3). Zona vermelha: the product path decides the promotion
cited and the quantity not guaranteed (Regras 3 e 5).
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from sustenido_sdr.catalog.cues import MessageCues, read_cues
from sustenido_sdr.catalog.models import (
    CatalogAnswer,
    CatalogItem,
    CatalogOutcome,
    CatalogRequest,
    ItemRole,
)
from sustenido_sdr.catalog.product_facts import (
    applied_promotion,
    detail_facts,
    inactive_promotion_fact,
    quantity_not_guaranteed_fact,
)
from sustenido_sdr.data.models import Availability, Product
from sustenido_sdr.facts import Fact

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sustenido_sdr.catalog.index import ProductIndex
    from sustenido_sdr.data.store import DataStore

logger = logging.getLogger(__name__)


def _answer(
    outcome: CatalogOutcome,
    items: Iterable[CatalogItem] = (),
    *,
    offer_handoff: bool = False,
) -> CatalogAnswer:
    shown = tuple(items)
    facts: tuple[Fact, ...] = tuple(fact for item in shown for fact in item.facts)
    return CatalogAnswer(outcome, shown, facts, None, None, offer_handoff)


class CatalogService:
    """Answers one `product` message. Collaborators come by constructor; after that nothing is
    read from disk, and `answer` only reads, so concurrent calls are safe."""

    def __init__(self, store: DataStore, index: ProductIndex) -> None:
        self._store = store
        self._index = index

    def answer(self, request: CatalogRequest) -> CatalogAnswer:
        """The answer by the decision order of the F06 spec (§6)."""
        started = time.monotonic()
        cues = read_cues(request.message, request.category)
        answer = self._decide(request, cues)
        # Outcome, counts, ids and time only: the message and the entities may carry personal
        # data (Regras 10 e 14).
        logger.debug(
            "Catalog answer: %s, %d item(s) %s, %.3f s",
            answer.outcome.value,
            len(answer.items),
            [item.product_id for item in answer.items],
            time.monotonic() - started,
        )
        return answer

    def _decide(self, request: CatalogRequest, cues: MessageCues) -> CatalogAnswer:
        if request.product is not None:
            match = self._store.search_products(request.product).match
            if match is not None:
                return self._requested(match, cues)
        return _answer(CatalogOutcome.NOT_FOUND)

    def _requested(self, product: Product, cues: MessageCues) -> CatalogAnswer:
        promotion = self._store.active_promotion(product.product_id)
        facts = list(detail_facts(product, promotion))
        if cues.mentions_promotion and applied_promotion(product, promotion) is None:
            facts.append(inactive_promotion_fact(product))
        offer_handoff = False
        available = product.availability is Availability.AVAILABLE
        # The stock is compared, never shown (Regra 3).
        if available and cues.quantity is not None and cues.quantity > product.stock_quantity:
            facts.append(quantity_not_guaranteed_fact(product))
            offer_handoff = True
        item = CatalogItem(
            product.product_id, ItemRole.REQUESTED, product.availability, tuple(facts)
        )
        return _answer(CatalogOutcome.PRODUCT, (item,), offer_handoff=offer_handoff)
