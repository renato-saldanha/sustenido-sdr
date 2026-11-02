"""Fixtures of the store information tests (F08 spec §7): the checked manual of the F03."""

from __future__ import annotations

import pytest

from sustenido_sdr.policies import PolicyManual, parse_policy_manual


@pytest.fixture(scope="session")
def manual(policy_pages: tuple[str, ...]) -> PolicyManual:
    """The checked manual, parsed once from the pages the F03 extraction read (no new read)."""
    return parse_policy_manual(policy_pages)
