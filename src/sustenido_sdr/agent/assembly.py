"""Composition root of the agent: the startup checks and the components (F05 spec §3 and §5).

`start_agent` registers the checks of the data (F02), the policy manual and index (F03) and the
product index (F06) after the ones of F01, runs the whole start-up and builds the agent over what
the checks left in memory: the data store, the manual, and the two vector indexes. This settles the
pending item of the F06 (DEVLOG 1.30 and 1.34): the product index that the check builds is the one
the `CatalogService` uses.

Once per process: the registry refuses a repeated check name, so a second call raises `ValueError`.
A failed check raises the `StartupError` of F01, with the message of the check, and no session is
created. Nothing is written to the history directory here.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence

from langchain_core.callbacks import BaseCallbackHandler

from sustenido_sdr.agent.calls import ModelCallPolicy
from sustenido_sdr.agent.pipeline import Agent, AgentComponents
from sustenido_sdr.agent.writer import WRITER_TEMPERATURE, MorganaWriter
from sustenido_sdr.catalog.checks import CatalogResources, register_catalog_checks
from sustenido_sdr.catalog.service import CatalogService
from sustenido_sdr.clock import build_clock
from sustenido_sdr.config import Settings
from sustenido_sdr.data.checks import register_data_checks
from sustenido_sdr.data.store import get_data_store
from sustenido_sdr.guardrails import Guardrails
from sustenido_sdr.orders import OrderLookup
from sustenido_sdr.policies.checks import PolicyResources, register_policy_checks
from sustenido_sdr.providers import build_chat_model
from sustenido_sdr.router import build_router
from sustenido_sdr.session import (
    SessionLocks,
    build_order_attempt_store,
    build_session_store,
)
from sustenido_sdr.startup import UNEXPECTED_ERROR_MESSAGE, StartupError, run_startup_checks
from sustenido_sdr.store_info import build_store_info

logger = logging.getLogger(__name__)


def start_agent(
    settings: Settings,
    *,
    on_result: Callable[[str], None] | None = None,
    callbacks: Sequence[BaseCallbackHandler] = (),
) -> Agent:
    """Run the startup checks and build the agent; `on_result` gets each passing line.

    The `callbacks` (the Langfuse handler of the `chat`, F16) go to the router and to the writer
    only: the embeddings and the indexes never receive them, so they are not traced.
    """
    policy_resources = PolicyResources()
    catalog_resources = CatalogResources()
    register_data_checks()
    register_policy_checks(policy_resources)
    register_catalog_checks(catalog_resources)
    run_startup_checks(settings, on_result=on_result)

    index = catalog_resources.index
    if index is None or policy_resources.manual is None or policy_resources.index is None:
        # The checks passed, so this is a bug of ours: the detail goes to the log.
        logger.error("The startup checks passed but left the manual or an index unbuilt")
        raise StartupError(UNEXPECTED_ERROR_MESSAGE)

    clock = build_clock(settings)
    store = get_data_store(settings)
    sessions = build_session_store(settings, clock)
    attempts = build_order_attempt_store(settings, clock)
    return Agent(
        AgentComponents(
            router=build_router(settings, callbacks),
            writer=MorganaWriter(build_chat_model(settings, WRITER_TEMPERATURE, callbacks)),
            catalog=CatalogService(store, index),
            store_info=build_store_info(policy_resources, clock),
            orders=OrderLookup(store, sessions, attempts, clock),
            guardrails=Guardrails(store),
            sessions=sessions,
            locks=SessionLocks(),
            clock=clock,
            calls=ModelCallPolicy(),
        )
    )
