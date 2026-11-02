"""Helpers for the data layer tests: raw CSV oracle and derived variations of a data copy.

Expected values are read from the raw CSVs (or come from the PRD numbers), never from the code
under test. Variations are written into a temporary copy; the versioned files stay untouched.
"""

from __future__ import annotations

import csv
import dataclasses
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from tests.conftest import DATA_DIR

CSV_PREFIX = "desafio_tecnico_ai_eng - "
Row = dict[str, str]


def csv_path(data_dir: Path, table: str) -> Path:
    return data_dir / f"{CSV_PREFIX}{table}.csv"


def read_rows(data_dir: Path, table: str) -> list[Row]:
    with csv_path(data_dir, table).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def raw_rows(table: str) -> list[Row]:
    """The versioned CSV, the independent oracle."""
    return read_rows(DATA_DIR, table)


def raw_row(table: str, key_column: str, key: int) -> Row:
    return next(row for row in raw_rows(table) if row[key_column] == str(key))


def _fieldnames(data_dir: Path, table: str) -> list[str]:
    with csv_path(data_dir, table).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream).fieldnames or [])


def _write_rows(data_dir: Path, table: str, fieldnames: list[str], rows: list[Row]) -> None:
    with csv_path(data_dir, table).open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def edit_rows(data_dir: Path, table: str, edit: Callable[[list[Row]], list[Row]]) -> None:
    """Rewrite one CSV of the copy with the rows `edit` returns (same header)."""
    fieldnames = _fieldnames(data_dir, table)
    _write_rows(data_dir, table, fieldnames, edit(read_rows(data_dir, table)))


def set_cell(
    data_dir: Path, table: str, key_column: str, key: int, column: str, value: str
) -> None:
    def edit(rows: list[Row]) -> list[Row]:
        for row in rows:
            if row[key_column] == str(key):
                row[column] = value
        return rows

    edit_rows(data_dir, table, edit)


def drop_row(data_dir: Path, table: str, key_column: str, key: int) -> None:
    edit_rows(data_dir, table, lambda rows: [r for r in rows if r[key_column] != str(key)])


def drop_column(data_dir: Path, table: str, column: str) -> None:
    fieldnames = [name for name in _fieldnames(data_dir, table) if name != column]
    rows = read_rows(data_dir, table)
    _write_rows(
        data_dir, table, fieldnames, [{name: row[name] for name in fieldnames} for row in rows]
    )


def add_column(data_dir: Path, table: str, column: str, value: str) -> None:
    fieldnames = [*_fieldnames(data_dir, table), column]
    rows = [{**row, column: value} for row in read_rows(data_dir, table)]
    _write_rows(data_dir, table, fieldnames, rows)


def iter_strings(value: Any) -> Iterator[str]:
    """Every string reachable from a record (dataclass fields, mappings, tuples)."""
    if isinstance(value, str):
        yield value
    elif dataclasses.is_dataclass(value) and not isinstance(value, type):
        for item in dataclasses.fields(value):
            yield from iter_strings(getattr(value, item.name))
    elif hasattr(value, "items"):
        for key, item in value.items():
            yield from iter_strings(key)
            yield from iter_strings(item)
    elif isinstance(value, tuple | list | set | frozenset):
        for item in value:
            yield from iter_strings(item)
