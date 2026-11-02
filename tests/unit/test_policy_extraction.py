"""Text extraction of the policies manual (SVC-EXTRACT-*, CLI-STARTUP-02)."""

from __future__ import annotations

import logging
import unicodedata
from pathlib import Path

import pytest

from sustenido_sdr.policies import PolicyManualError, extract_pdf_pages
from sustenido_sdr.policies.extraction import normalize_text
from tests.conftest import DATA_DIR

PDF_NAME = "políticas_da_loja.pdf"
TRUNCATED_BYTES = 1024
# Oracle: the F01 message (spec M1), copied from the contract.
UNREADABLE_MESSAGE = (
    "Arquivo de dados não encontrado ou ilegível: políticas_da_loja.pdf. "
    "Confira se o arquivo está na pasta de dados."
)


def _truncated_pdf(tmp_path: Path) -> Path:
    target = tmp_path / PDF_NAME
    target.write_bytes((DATA_DIR / PDF_NAME).read_bytes()[:TRUNCATED_BYTES])
    return target


def test_extracts_eight_pages_in_order(policy_pages: tuple[str, ...]) -> None:
    assert len(policy_pages) == 8
    assert "Versão 2.1" in policy_pages[0]
    assert "Sobre a Empório da Música" in policy_pages[1]
    assert "Disposições Finais" in policy_pages[7]


def test_text_is_nfc_without_replacement_character(policy_pages: tuple[str, ...]) -> None:
    for text in policy_pages:
        assert "�" not in text
        assert text == unicodedata.normalize("NFC", text)
    assert "Código de Defesa do Consumidor" in policy_pages[3]


def test_each_page_is_one_line_of_collapsed_spaces(policy_pages: tuple[str, ...]) -> None:
    for text in policy_pages:
        assert "\n" not in text
        assert "  " not in text
        assert text == text.strip()


def test_truncated_pdf_is_unreadable(tmp_path: Path) -> None:
    with pytest.raises(PolicyManualError) as info:
        extract_pdf_pages(_truncated_pdf(tmp_path))
    assert info.value.message == UNREADABLE_MESSAGE
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


def test_missing_pdf_is_unreadable(tmp_path: Path) -> None:
    with pytest.raises(PolicyManualError) as info:
        extract_pdf_pages(tmp_path / PDF_NAME)
    assert info.value.message == UNREADABLE_MESSAGE
    assert info.value.__context__ is None


def test_pypdf_warnings_do_not_reach_stderr(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    from pypdf import PdfReader

    broken = _truncated_pdf(tmp_path)
    # Control: pypdf itself warns about this file, so the silence below is our doing.
    with caplog.at_level(logging.WARNING), pytest.raises(Exception):  # noqa: B017, PT011
        PdfReader(broken).pages[0].extract_text()
    assert any(record.name.startswith("pypdf") for record in caplog.records)

    caplog.clear()
    with caplog.at_level(logging.WARNING), pytest.raises(PolicyManualError):
        extract_pdf_pages(broken)
    assert [r for r in caplog.records if r.name.startswith("pypdf")] == []


def test_pypdf_logger_level_is_restored(tmp_path: Path) -> None:
    pypdf_logger = logging.getLogger("pypdf")
    before = pypdf_logger.level
    with pytest.raises(PolicyManualError):
        extract_pdf_pages(_truncated_pdf(tmp_path))
    assert pypdf_logger.level == before


def test_normalization_removes_invisible_characters() -> None:
    raw = "Em​pó­rio‌ da Mú‍sica﻿ \n  loja\t\tonline"
    assert normalize_text(raw) == "Empório da Música loja online"


def test_normalization_composes_unicode() -> None:
    decomposed = "Empório"
    assert normalize_text(decomposed) == "Empório"
