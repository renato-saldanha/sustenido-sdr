"""Building the service from the startup resources of the F03, and its dependencies (F08 spec §2,
§5)."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import sustenido_sdr.store_info as store_info_package
from sustenido_sdr.policies import PolicyIndex, PolicyManual, PolicyResources
from sustenido_sdr.store_info import StoreInfoTopic, build_store_info
from tests.unit.store_info.conftest import clock_at

# F01 (clock, facts) and F03 (policies), plus the package itself (PRD §8).
ALLOWED_IMPORTS = {"clock", "facts", "policies", "store_info"}


def test_build_from_policy_resources(manual: PolicyManual, keyword_index: PolicyIndex) -> None:
    service = build_store_info(PolicyResources(manual=manual, index=keyword_index), clock_at())
    answer = service.answer("qual o horário de sábado?", StoreInfoTopic.HOURS)
    assert answer.sections == ("2",)
    assert "Sábado: 09:00 às 13:00" in answer.facts[0].canonical


def test_build_refuses_incomplete_resources(manual: PolicyManual) -> None:
    for resources in (PolicyResources(), PolicyResources(manual=manual)):
        with pytest.raises(ValueError):
            build_store_info(resources, clock_at())


def _project_imports(path: Path) -> set[str]:
    """The first name after `sustenido_sdr.` of every import in the module."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module == "sustenido_sdr":
            modules = [f"sustenido_sdr.{alias.name}" for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules = [node.module]
        else:
            continue
        found.update(
            module.split(".")[1] for module in modules if module.startswith("sustenido_sdr.")
        )
    return found


def test_store_info_imports_only_f01_and_f03() -> None:
    package_dir = Path(store_info_package.__file__).parent
    modules = sorted(package_dir.glob("*.py"))
    assert len(modules) >= 5
    found = set().union(*(_project_imports(path) for path in modules))
    assert "policies" in found
    assert found <= ALLOWED_IMPORTS
