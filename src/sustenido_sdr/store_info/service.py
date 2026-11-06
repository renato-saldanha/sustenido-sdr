"""The store information service (F08 spec §5): policy facts for one question.

A known topic reads fixed sections of the checked manual, without a search: the embeddings double
of the `fake` mode has no meaning, and the PRD already keeps contacts and hours out of the search
(PRD §6 F03). A question without a topic, or with `other`, goes to the F03 search. The interface
is synchronous: the F05 calls it with `asyncio.to_thread` and owns the timeout and the retries of
the embeddings, so the typed errors of the F03 pass through unchanged.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from decimal import Decimal
from typing import Protocol

from sustenido_sdr.clock import Clock
from sustenido_sdr.facts import Fact
from sustenido_sdr.policies import PolicyManual, PolicyPassage, PolicyResources
from sustenido_sdr.policies.index import POLICY_TOP_K
from sustenido_sdr.store_info import content, shipping
from sustenido_sdr.store_info.models import (
    ShippingInfo,
    StoreInfoAnswer,
    StoreInfoTopic,
    StoreStatus,
    UnknownSubject,
)
from sustenido_sdr.store_info.status import HOURS_SECTION, store_status

logger = logging.getLogger(__name__)

CAMPAIGN_SECTIONS = ("6.1", "6.2")
INCOMPLETE_RESOURCES_MESSAGE = (
    "store info needs the policy manual and the policy index built by the startup checks"
)


class PolicySearch(Protocol):
    """The operation of the F03 `PolicyIndex` the service needs; a test double may stand in."""

    def search(
        self, query: str, *, k: int = POLICY_TOP_K, min_similarity: float | None = None
    ) -> list[PolicyPassage]: ...


def _unique(sections: Iterable[str]) -> tuple[str, ...]:
    """The sections in their order, without repeats."""
    return tuple(dict.fromkeys(sections))


class StoreInfo:
    """Policy facts for a question, from the checked manual, the policy index and the clock."""

    def __init__(self, manual: PolicyManual, index: PolicySearch, clock: Clock) -> None:
        self._manual = manual
        self._index = index
        self._clock = clock

    def status(self) -> StoreStatus:
        """The store status at the instant of the injected clock; neither manual nor index."""
        return store_status(self._clock.now())

    def answer(
        self,
        question: str,
        topic: StoreInfoTopic | None = None,
        *,
        order_total: Decimal | None = None,
        destination: str | None = None,
    ) -> StoreInfoAnswer:
        """The facts for the question (spec §5). `topic=None` reads as `other`, `order_total`
        only weighs on shipping and a blank `destination` reads as absent.

        A topic outside the list or an `order_total` that is not a finite `Decimal` above zero
        raises `ValueError`; a failing search raises the `EmbeddingError` of the F03.
        """
        resolved = StoreInfoTopic.OTHER if topic is None else StoreInfoTopic(topic)
        total = shipping.checked_order_total(order_total)
        subject = content.unknown_subject(question)
        if subject is not None:
            result = self._no_information(resolved, subject)
        else:
            result = self._from_sections(question, resolved, total, destination)
        self._log(result)
        return result

    def _no_information(self, topic: StoreInfoTopic, subject: UnknownSubject) -> StoreInfoAnswer:
        # A subject the manual does not cover: no facts and no search (spec §5, step 1).
        return StoreInfoAnswer(
            topic=topic,
            facts=(),
            sections=(),
            no_information=True,
            offer_handoff=True,
            unknown_subject=subject,
            store_status=None,
            shipping=None,
            see_active_promotions=False,
        )

    def _selected_sections(self, question: str, topic: StoreInfoTopic) -> tuple[str, ...]:
        if topic is StoreInfoTopic.OTHER:
            # The defaults of the index: up to 4 chunks at or above its threshold.
            return _unique(passage.section for passage in self._index.search(question))
        return content.TOPIC_SECTIONS[topic]

    def _from_sections(
        self,
        question: str,
        topic: StoreInfoTopic,
        total: Decimal | None,
        destination: str | None,
    ) -> StoreInfoAnswer:
        facts: list[Fact] = []
        sections: list[str] = []
        info: ShippingInfo | None = None
        current: StoreStatus | None = None
        for section in self._selected_sections(question, topic):
            if section in shipping.SHIPPING_SECTIONS:
                if info is None:
                    region = shipping.resolve_region(question, destination)
                    info = shipping.shipping_info(region, total)
                found = shipping.shipping_section_facts(self._manual, section, info)
            else:
                found = content.section_facts(self._manual, section)
            if not found:
                continue
            sections.append(section)
            facts.extend(found)
            if section == HOURS_SECTION:
                # The status facts come right after the facts of §2 (spec §5, step 5).
                current = self.status()
                facts.extend(current.facts)
        no_information = not facts
        return StoreInfoAnswer(
            topic=topic,
            facts=tuple(facts),
            sections=tuple(sections),
            no_information=no_information,
            # The hand-off offer goes with "no information" and only with it.
            offer_handoff=no_information,
            unknown_subject=None,
            store_status=current,
            shipping=info if any(s in shipping.SHIPPING_SECTIONS for s in sections) else None,
            see_active_promotions=any(s in CAMPAIGN_SECTIONS for s in sections),
        )

    @staticmethod
    def _log(answer: StoreInfoAnswer) -> None:
        # Topic, sections, region and flags only: never the question, the destination nor the
        # order value, which can hold personal data (Regras 10 e 14).
        logger.debug(
            "Store info answer: topic %s, sections %s, region %s, no information %s, "
            "unknown subject %s, active promotions %s",
            answer.topic.value,
            ",".join(answer.sections) or "none",
            answer.shipping.region.value if answer.shipping is not None else "none",
            answer.no_information,
            answer.unknown_subject.value if answer.unknown_subject is not None else "none",
            answer.see_active_promotions,
        )


def build_store_info(resources: PolicyResources, clock: Clock) -> StoreInfo:
    """The service over the manual and the index the F03 startup checks left in `resources`."""
    if resources.manual is None or resources.index is None:
        raise ValueError(INCOMPLETE_RESOURCES_MESSAGE)
    return StoreInfo(resources.manual, resources.index, clock)
