"""The package imports only its dependency closure and exposes the public interface (F09 spec §2).

F09 depends on F01, F02 and F04 only (PRD §8): it never calls the model, so it imports no
provider, no LangChain and no other handler.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

import sustenido_sdr.guardrails as guardrails_package

PACKAGE_DIR = Path(guardrails_package.__file__).parent
ALLOWED_PREFIXES = (
    "sustenido_sdr.guardrails",
    "sustenido_sdr.facts",
    "sustenido_sdr.logging",
    "sustenido_sdr.data",
    "sustenido_sdr.router.models",
)
FORBIDDEN_PREFIXES = (
    "sustenido_sdr.policies",
    "sustenido_sdr.catalog",
    "sustenido_sdr.orders",
    "sustenido_sdr.store_info",
    "sustenido_sdr.session",
    "sustenido_sdr.providers",
    "langchain",
    "pandas",
)
PUBLIC_NAMES = {
    "Guardrails",
    "safe_text",
    "ValueKind",
    "ViolationKind",
    "ScopeKind",
    "GuardStatus",
    "Violation",
    "ValidationResult",
    "ScopeResponse",
    "GuardOutcome",
    "Regenerate",
    "HANDOFF_MESSAGE",
    "UNKNOWN_PRODUCT_TEXT",
    "NO_FACTS_SAFE_TEXT",
    "PRIVACY_SAFE_TEXT",
}


def _is_type_checking(node: ast.If) -> bool:
    return isinstance(node.test, ast.Name) and node.test.id == "TYPE_CHECKING"


def imported_modules(path: Path, *, at_run_time: bool) -> set[str]:
    """The modules a source file imports; with `at_run_time`, not those under `TYPE_CHECKING`."""
    names: set[str] = set()

    def visit(nodes: list[ast.stmt]) -> None:
        for node in nodes:
            if isinstance(node, ast.If) and _is_type_checking(node):
                if not at_run_time:
                    visit(node.body)
                visit(node.orelse)
            elif isinstance(node, ast.Import):
                names.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                assert node.level == 0, "imports are absolute"
                names.add(node.module or "")
            else:
                for field in ("body", "orelse", "finalbody"):
                    visit(getattr(node, field, []))

    visit(ast.parse(path.read_text(encoding="utf-8")).body)
    return names


def _belongs_to(module: str, prefixes: tuple[str, ...]) -> bool:
    return any(module == prefix or module.startswith(f"{prefix}.") for prefix in prefixes)


def test_package_imports_only_its_dependency_closure() -> None:
    sources = sorted(PACKAGE_DIR.glob("*.py"))
    assert len(sources) >= 8
    for path in sources:
        for module in imported_modules(path, at_run_time=False):
            top = module.split(".")[0]
            if top in sys.stdlib_module_names or top == "__future__":
                continue
            assert _belongs_to(module, ALLOWED_PREFIXES), f"{path.name} imports {module}"
            assert not _belongs_to(module, FORBIDDEN_PREFIXES), f"{path.name} imports {module}"


def test_the_store_is_imported_only_for_annotations() -> None:
    # Importing the store at run time would load pandas with the package.
    for path in sorted(PACKAGE_DIR.glob("*.py")):
        assert "sustenido_sdr.data.store" not in imported_modules(path, at_run_time=True)


@pytest.mark.parametrize("name", sorted(PUBLIC_NAMES))
def test_public_interface(name: str) -> None:
    assert name in guardrails_package.__all__
    assert hasattr(guardrails_package, name)
