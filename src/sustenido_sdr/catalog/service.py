"""The `product` intent handler (F06 spec §5, §6): catalog facts for the F05 fact block.

Decision order: a product named with a single match gets its detailed facts and, when it is not
available, up to 3 alternatives of its category or the nearest available product; several
candidates are `ambiguous`; no candidate is `empty_category` or `not_found`; without a product, a
mention of a promotion lists the active ones; a category that exists without products is
`empty_category`, an unknown one without a type qualifier is `not_found`; a recommendation cue, or
no category, price cap or type qualifier at all, is an open question answered through the product
index; the rest is a listing.

Every value comes from the exact query of F02 (Regra 1), also in the open question, where the
index only orders the ids; the handler never writes text to the customer. The availability is
F02's (`Product.availability`), and the stock is only compared with the quantity asked, never
shown (Regra 3). Zona vermelha: the product path decides the promotion cited, the quantity not
guaranteed and the alternatives, and the promotions list keeps only available products (Regras 3,
5 e 6).
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from sustenido_sdr.catalog.alternatives import select_alternatives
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
    empty_category_facts,
    inactive_promotion_fact,
    quantity_not_guaranteed_fact,
    summary_facts,
)
from sustenido_sdr.data.models import Availability, Category, Product
from sustenido_sdr.facts import Fact

if TYPE_CHECKING:
    from collections.abc import Iterable

    from sustenido_sdr.catalog.index import ProductIndex
    from sustenido_sdr.data.store import DataStore

logger = logging.getLogger(__name__)

LISTING_MAX_ITEMS = 5
PROMOTIONS_MAX_ITEMS = 5
OPEN_QUESTION_MAX_ITEMS = 3
_ELECTRONICS_YES = "yes"


def _answer(
    outcome: CatalogOutcome,
    items: Iterable[CatalogItem] = (),
    *,
    answer_facts: tuple[Fact, ...] = (),
    total: int | None = None,
    offer_handoff: bool = False,
) -> CatalogAnswer:
    """The answer with the whole fact tuple: its own facts, then each item's, in item order."""
    shown = tuple(items)
    facts = (*answer_facts, *(fact for item in shown for fact in item.facts))
    remaining = None if total is None else total - len(shown)
    return CatalogAnswer(outcome, shown, facts, total, remaining, offer_handoff)


def _matches_type(product: Product, cues: MessageCues) -> bool:
    """The type qualifiers only filter a product that has the spec (F06 spec §6, Listagem)."""
    strings = product.specs.get("strings")
    if cues.string_types and strings is not None and strings not in cues.string_types:
        return False
    electronics = product.specs.get("electronics")
    not_electric = electronics is not None and electronics != _ELECTRONICS_YES
    return not (cues.wants_electronics and not_electric)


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
            return self._by_name(request.product, cues)
        if cues.mentions_promotion:
            return self._promotions()
        categories: tuple[Category, ...] = ()
        if request.category is not None:
            categories = self._store.resolve_category(request.category)
            if categories and all(category.is_empty for category in categories):
                return self._empty(categories)
            if not categories and not cues.has_type_qualifier:
                return _answer(CatalogOutcome.NOT_FOUND)
        has_filter = (
            request.category is not None or request.max_price is not None or cues.has_type_qualifier
        )
        if cues.asks_recommendation or not has_filter:
            return self._open_question(request, categories, cues)
        return self._listing(request, categories, cues)

    def _by_name(self, text: str, cues: MessageCues) -> CatalogAnswer:
        result = self._store.search_products(text)
        if result.match is not None:
            return self._requested(result.match, cues)
        if result.candidates:
            items = [self._summary(c.product, ItemRole.CANDIDATE) for c in result.candidates]
            return _answer(CatalogOutcome.AMBIGUOUS, items, total=result.total)
        # No candidate: the name may be a category that exists without products ("violino").
        categories = self._store.resolve_category(text)
        if categories and all(category.is_empty for category in categories):
            return self._empty(categories)
        return _answer(CatalogOutcome.NOT_FOUND)

    def _summary(self, product: Product, role: ItemRole) -> CatalogItem:
        promotion = self._store.active_promotion(product.product_id)
        facts = summary_facts(product, promotion)
        return CatalogItem(product.product_id, role, product.availability, facts)

    def _detail(self, product: Product, role: ItemRole) -> CatalogItem:
        promotion = self._store.active_promotion(product.product_id)
        facts = detail_facts(product, promotion)
        return CatalogItem(product.product_id, role, product.availability, facts)

    def _empty(self, categories: tuple[Category, ...]) -> CatalogAnswer:
        facts = tuple(fact for category in categories for fact in empty_category_facts(category))
        return _answer(CatalogOutcome.EMPTY_CATEGORY, answer_facts=facts)

    def _filtered(
        self, request: CatalogRequest, categories: tuple[Category, ...], cues: MessageCues
    ) -> list[Product]:
        """Available products in the category, up to the table price cap and of the type asked,
        in the F02 order (price, then id). An unresolved category does not filter."""
        result = self._store.filter_products(
            category=request.category if categories else None,
            max_price=request.max_price,
            availability=Availability.AVAILABLE,
        )
        return [product for product in result.products if _matches_type(product, cues)]

    def _listing(
        self, request: CatalogRequest, categories: tuple[Category, ...], cues: MessageCues
    ) -> CatalogAnswer:
        products = self._filtered(request, categories, cues)
        items = [self._summary(p, ItemRole.LISTED) for p in products[:LISTING_MAX_ITEMS]]
        return _answer(CatalogOutcome.LISTING, items, total=len(products))

    def _open_question(
        self, request: CatalogRequest, categories: tuple[Category, ...], cues: MessageCues
    ) -> CatalogAnswer:
        """Up to 3 available products, in order of similarity to the message, that also pass the
        exact filters. The index only orders the ids; every fact comes from the store (Regra 1).
        There is no similarity threshold: the router already decided this is a product question."""
        eligible = {p.product_id: p for p in self._filtered(request, categories, cues)}
        suggested = []
        for product_id in self._index.ranked_ids(request.message):
            product = eligible.get(product_id)
            if product is None:
                continue
            suggested.append(product)
            if len(suggested) == OPEN_QUESTION_MAX_ITEMS:
                break
        items = [self._detail(p, ItemRole.SUGGESTED) for p in suggested]
        return _answer(CatalogOutcome.OPEN_QUESTION, items)

    def _promotions(self) -> CatalogAnswer:
        """The active promotions of available products, never the manual's campaigns (Regra 6)."""
        promoted = []
        for promotion in self._store.active_promotions():
            product = self._store.get_product(promotion.product_id)
            if product is not None and applied_promotion(product, promotion) is not None:
                promoted.append(product)
        items = [self._summary(p, ItemRole.PROMOTED) for p in promoted[:PROMOTIONS_MAX_ITEMS]]
        return _answer(CatalogOutcome.PROMOTIONS, items, total=len(promoted))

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
        items = [
            CatalogItem(product.product_id, ItemRole.REQUESTED, product.availability, tuple(facts))
        ]
        if not available:
            # Equivalents are available products of the same category, from the exact query of
            # F02 (Regra 3); with none in the price range, the team is offered.
            pool = self._store.filter_products(
                category=product.category_id, availability=Availability.AVAILABLE
            ).products
            selection = select_alternatives(product, pool)
            items.extend(self._summary(p, ItemRole.ALTERNATIVE) for p in selection.alternatives)
            if selection.nearest is not None:
                items.append(self._summary(selection.nearest, ItemRole.NEAREST))
            offer_handoff = selection.offer_handoff
        return _answer(CatalogOutcome.PRODUCT, items, offer_handoff=offer_handoff)
