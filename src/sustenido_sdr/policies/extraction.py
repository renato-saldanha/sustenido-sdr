"""Text extraction of the policies manual (F03 spec §3, §4).

`pypdf` reads the PDF page by page; each page comes back as one NFC line with the spaces
collapsed, because the extraction scatters line breaks between words ("Campo\\n \\nGrande"). The
structure (headings, tables, lists) is rebuilt from that text by `manual` and `tables`.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from pathlib import Path

from sustenido_sdr.startup import DATA_FILE_MESSAGE

logger = logging.getLogger(__name__)

PYPDF_LOGGER_NAME = "pypdf"
# Zero-width characters and the soft hyphen are removed; the no-break space becomes a space.
_INVISIBLE_CHARACTERS = dict.fromkeys(map(ord, "​‌‍﻿­"))
_NO_BREAK_SPACE = " "
_WHITESPACE = re.compile(r"\s+")


class PolicyManualError(Exception):
    """The manual cannot be loaded; `message` is ready to show to the user, in Portuguese."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def normalize_text(text: str) -> str:
    """NFC, no invisible characters, and every run of whitespace collapsed to one space."""
    cleaned = text.translate(_INVISIBLE_CHARACTERS).replace(_NO_BREAK_SPACE, " ")
    return _WHITESPACE.sub(" ", unicodedata.normalize("NFC", cleaned)).strip()


def extract_pdf_pages(path: Path) -> tuple[str, ...]:
    """The normalized text of each page, in order. Any `pypdf` failure becomes the F01
    unreadable-file message; the library's exception is not kept (its text is third-party)."""
    # Imported here: pypdf costs ~0.25 s and the `check` command imports this package just to
    # register the startup checks.
    from pypdf import PdfReader

    pypdf_logger = logging.getLogger(PYPDF_LOGGER_NAME)
    previous_level = pypdf_logger.level
    # pypdf warns about malformed files ("EOF marker not found"); the message that matters is ours.
    pypdf_logger.setLevel(logging.ERROR)
    pages: tuple[str, ...] = ()
    unreadable = False
    try:
        reader = PdfReader(path)
        pages = tuple(normalize_text(page.extract_text() or "") for page in reader.pages)
    except Exception as error:  # noqa: BLE001 - third-party boundary: only the type is kept
        logger.debug("Policy PDF unreadable: %s (%s)", path.name, type(error).__name__)
        unreadable = True
    finally:
        pypdf_logger.setLevel(previous_level)
    # Raised outside the `except`: neither cause nor context carries the library's text.
    if unreadable:
        raise PolicyManualError(DATA_FILE_MESSAGE.format(name=path.name))
    return pages
