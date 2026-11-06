"""The data quality report: known anomalies, log lines and no personal data (SVC-QUALITY-*)."""

from __future__ import annotations

import logging
import re
from pathlib import Path

import pytest

from sustenido_sdr.data.models import QualityIssue
from sustenido_sdr.data.store import DataStore, load_data_store
from tests.unit.data.helpers import raw_rows, set_cell

QUALITY_LOGGER = "sustenido_sdr.data.quality"
EXPECTED_CODES = [
    "order_total_mismatch",
    "status_stock_conflict",
    "order_with_coming_soon_product",
    "empty_category",
    "active_promotions",
    "duplicate_email",
]
EXPECTED_IDS = {
    "order_total_mismatch": (3, 20),
    "status_stock_conflict": (96, 130, 136),
    "order_with_coming_soon_product": (3, 14),
    "empty_category": (6, 7, 8),
    "active_promotions": (127, 121, 90, 94),
    "duplicate_email": (11, 43),
}


def by_code(store: DataStore) -> dict[str, QualityIssue]:
    return {issue.code: issue for issue in store.quality_report.issues}


def test_report_lists_the_six_known_anomalies(store: DataStore) -> None:
    report = store.quality_report
    assert report.warning_count == 6
    assert [issue.code for issue in report.issues] == EXPECTED_CODES
    issues = by_code(store)
    for code, ids in EXPECTED_IDS.items():
        assert issues[code].ids == ids
    assert "4 of 25" in issues["active_promotions"].message


def test_report_is_logged_as_warnings(data_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    loaded = load_data_store(data_dir)
    lines = [r for r in caplog.records if r.name == QUALITY_LOGGER]
    assert len(lines) == 6
    assert all(r.levelno == logging.WARNING for r in lines)
    for record, issue in zip(lines, loaded.quality_report.issues, strict=True):
        text = record.getMessage()
        assert issue.code in text
        for item in issue.ids:
            assert str(item) in text


def test_load_logs_nothing_else_at_info(data_dir: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    load_data_store(data_dir)
    data_records = [r for r in caplog.records if r.name.startswith("sustenido_sdr.data")]
    assert {r.name for r in data_records} == {QUALITY_LOGGER}


def test_report_has_no_personal_data(
    store: DataStore, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    load_data_store(data_dir)
    customers = raw_rows("customers")
    names = {row["name"] for row in customers}
    emails = {row["email"].lower() for row in customers}
    phones = {re.sub(r"[^0-9]", "", row["phone"]) for row in customers}
    text = "\n".join(
        [r.getMessage() for r in caplog.records if r.name.startswith("sustenido_sdr.data")]
        + [issue.message for issue in store.quality_report.issues]
    )
    lowered = text.lower()
    assert not [name for name in names if name.lower() in lowered]
    assert not [email for email in emails if email in lowered]
    digits = re.sub(r"[^0-9]", "", text)
    assert not [phone for phone in phones if phone in digits]
    assert not [phone for phone in phones if phone[-9:] in digits]
    assert "@" not in text


def test_discarded_row_message_has_no_cell_value(data_dir: Path) -> None:
    set_cell(data_dir, "customers", "customer_id", 2, "name", "")
    loaded = load_data_store(data_dir)
    (discarded,) = [i for i in loaded.quality_report.issues if i.code == "discarded_row"]
    assert discarded.table == "customers"
    assert discarded.ids == (2,)
