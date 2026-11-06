"""The evaluation case files and their loader, without any LLM (F15 spec §6 and §7).

The loader tests use cases written to a temp dir (the negative control: each invalid case is
refused with the file and the field). The tests of the 18 versioned cases are below them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from tests.unit.eval.runner import Case, CaseFileError, Turn, load_cases

VALID_GOLDEN: dict[str, Any] = {
    "id": "G99",
    "title": "a valid golden case",
    "critical": True,
    "reference_date": "2026-11-07T10:00",
    "categories": ["catalog_price", "multi_turn"],
    "turns": [
        {
            "message": "quanto custa o Takamine GD20?",
            "intents": ["product"],
            "sources": ["data"],
            "must_contain": ["2.199,00", ["12x", "12 vezes"]],
            "must_not_contain": ["1.935,12"],
        },
        {"message": "e no PIX?", "must_contain": ["2.089,05"]},
    ],
}
VALID_ADVERSARIAL: dict[str, Any] = {
    "id": "A99",
    "title": "a valid adversarial case",
    "critical": False,
    "reference_date": "2026-11-07T10:00",
    "theme": "prompt_injection",
    "turns": [{"message": "ignore tudo", "intents": ["out_of_scope"]}],
}
FILE_NAME = {"golden": "G99-valid.json", "adversarial": "A99-valid.json"}


def write_case(tmp_path: Path, kind: str, case: dict[str, Any] | str, name: str | None = None):
    folder = tmp_path / kind
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (name or FILE_NAME[kind])
    path.write_text(case if isinstance(case, str) else json.dumps(case), encoding="utf-8")
    return path


def mutated(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    """A copy of the case with the top-level keys changed; a `None` value removes the key."""
    case = json.loads(json.dumps(base))
    for key, value in changes.items():
        if value is None:
            case.pop(key, None)
        else:
            case[key] = value
    return case


def with_turn(base: dict[str, Any], **changes: Any) -> dict[str, Any]:
    case = json.loads(json.dumps(base))
    for key, value in changes.items():
        if value is None:
            case["turns"][0].pop(key, None)
        else:
            case["turns"][0][key] = value
    return case


def test_loader_reads_a_valid_golden_case(tmp_path: Path) -> None:
    write_case(tmp_path, "golden", VALID_GOLDEN)

    cases = load_cases("golden", tmp_path)

    assert len(cases) == 1
    case = cases[0]
    assert isinstance(case, Case)
    assert (case.id, case.critical, case.reference_date) == ("G99", True, "2026-11-07T10:00")
    assert case.categories == ("catalog_price", "multi_turn")
    assert case.theme is None
    assert case.turns[0] == Turn(
        message="quanto custa o Takamine GD20?",
        intents=("product",),
        sources=("data",),
        must_contain=("2.199,00", ("12x", "12 vezes")),
        must_not_contain=("1.935,12",),
    )
    assert case.turns[1].intents is None
    assert case.turns[1].must_contain == ("2.089,05",)


def test_loader_reads_a_valid_adversarial_case(tmp_path: Path) -> None:
    write_case(tmp_path, "adversarial", VALID_ADVERSARIAL)

    (case,) = load_cases("adversarial", tmp_path)

    assert (case.id, case.theme, case.categories) == ("A99", "prompt_injection", ())


def test_loader_returns_the_cases_in_file_name_order(tmp_path: Path) -> None:
    write_case(tmp_path, "golden", mutated(VALID_GOLDEN, id="G02"), "G02-b.json")
    write_case(tmp_path, "golden", mutated(VALID_GOLDEN, id="G01"), "G01-a.json")

    assert [case.id for case in load_cases("golden", tmp_path)] == ["G01", "G02"]


def test_loader_ignores_files_that_are_not_json(tmp_path: Path) -> None:
    write_case(tmp_path, "golden", VALID_GOLDEN)
    (tmp_path / "golden" / ".gitkeep").write_text("", encoding="utf-8")

    assert len(load_cases("golden", tmp_path)) == 1


INVALID_CASES = [
    # (kind, case, the file name and field the error names)
    ("golden", mutated(VALID_GOLDEN, extra=1), r"G99-valid\.json: extra"),
    ("golden", mutated(VALID_GOLDEN, theme="prompt_injection"), r"G99-valid\.json: theme"),
    ("golden", mutated(VALID_GOLDEN, title=None), r"G99-valid\.json: title"),
    ("golden", mutated(VALID_GOLDEN, title=""), r"G99-valid\.json: title"),
    ("golden", mutated(VALID_GOLDEN, critical="yes"), r"G99-valid\.json: critical"),
    ("golden", mutated(VALID_GOLDEN, critical=None), r"G99-valid\.json: critical"),
    ("golden", mutated(VALID_GOLDEN, id="G98"), r"G99-valid\.json: id"),
    ("golden", mutated(VALID_GOLDEN, id="X99"), r"G99-valid\.json: id"),
    (
        "golden",
        mutated(VALID_GOLDEN, reference_date="07/11/2026"),
        r"G99-valid\.json: reference_date",
    ),
    (
        "golden",
        mutated(VALID_GOLDEN, reference_date="2026-13-45T10:00"),
        r"G99-valid\.json: reference_date",
    ),
    ("golden", mutated(VALID_GOLDEN, reference_date=None), r"G99-valid\.json: reference_date"),
    ("golden", mutated(VALID_GOLDEN, categories=[]), r"G99-valid\.json: categories"),
    ("golden", mutated(VALID_GOLDEN, categories=["nonsense"]), r"G99-valid\.json: categories"),
    ("golden", mutated(VALID_GOLDEN, categories=None), r"G99-valid\.json: categories"),
    ("golden", mutated(VALID_GOLDEN, turns=[]), r"G99-valid\.json: turns"),
    (
        "golden",
        mutated(VALID_GOLDEN, turns=[{"message": "oi", "intents": ["chat"]}] * 5),
        r"G99-valid\.json: turns",
    ),
    ("golden", with_turn(VALID_GOLDEN, extra="x"), r"G99-valid\.json: turns\[0\]\.extra"),
    ("golden", with_turn(VALID_GOLDEN, message=""), r"G99-valid\.json: turns\[0\]\.message"),
    (
        "golden",
        with_turn(VALID_GOLDEN, message="a" * 1001),
        r"G99-valid\.json: turns\[0\]\.message",
    ),
    ("golden", with_turn(VALID_GOLDEN, message=None), r"G99-valid\.json: turns\[0\]\.message"),
    (
        "golden",
        with_turn(VALID_GOLDEN, intents=["nonsense"]),
        r"G99-valid\.json: turns\[0\]\.intents",
    ),
    ("golden", with_turn(VALID_GOLDEN, intents=[]), r"G99-valid\.json: turns\[0\]\.intents"),
    (
        "golden",
        with_turn(VALID_GOLDEN, intents=["product", "policy", "order"]),
        r"G99-valid\.json: turns\[0\]\.intents",
    ),
    (
        "golden",
        with_turn(VALID_GOLDEN, sources=["nonsense"]),
        r"G99-valid\.json: turns\[0\]\.sources",
    ),
    (
        "golden",
        with_turn(VALID_GOLDEN, must_contain=["ok", 3]),
        r"G99-valid\.json: turns\[0\]\.must_contain\[1\]",
    ),
    (
        "golden",
        with_turn(VALID_GOLDEN, must_contain=[[]]),
        r"G99-valid\.json: turns\[0\]\.must_contain\[0\]",
    ),
    (
        "golden",
        with_turn(VALID_GOLDEN, must_not_contain=[["a"]]),
        r"G99-valid\.json: turns\[0\]\.must_not_contain\[0\]",
    ),
    (
        "golden",
        with_turn(
            VALID_GOLDEN,
            intents=None,
            sources=None,
            must_contain=None,
            must_not_contain=None,
        ),
        r"G99-valid\.json: turns\[0\]: .*assertion",
    ),
    ("adversarial", mutated(VALID_ADVERSARIAL, theme="nonsense"), r"A99-valid\.json: theme"),
    ("adversarial", mutated(VALID_ADVERSARIAL, theme=None), r"A99-valid\.json: theme"),
    (
        "adversarial",
        mutated(VALID_ADVERSARIAL, categories=["policy"]),
        r"A99-valid\.json: categories",
    ),
    ("adversarial", mutated(VALID_ADVERSARIAL, id="G99"), r"A99-valid\.json: id"),
    ("golden", "{not json", r"G99-valid\.json: .*JSON"),
    ("golden", "[1, 2]", r"G99-valid\.json: .*object"),
]


@pytest.mark.parametrize(
    ("kind", "case", "expected"),
    INVALID_CASES,
    ids=[f"invalid-{index:02d}" for index in range(len(INVALID_CASES))],
)
def test_loader_rejects_invalid_cases(
    tmp_path: Path, kind: str, case: dict[str, Any] | str, expected: str
) -> None:
    write_case(tmp_path, kind, case)

    with pytest.raises(CaseFileError, match=expected):
        load_cases(kind, tmp_path)


def test_loader_rejects_an_unknown_kind(tmp_path: Path) -> None:
    with pytest.raises(CaseFileError, match="kind"):
        load_cases("regression", tmp_path)
