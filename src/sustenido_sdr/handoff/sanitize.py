"""Sanitization of the handoff summary and contact (PRD section 6 F10; Regra 16).

The summary comes from the orchestration (F05) and may carry whatever the customer typed, so the
file never receives a CPF, a card number, a password, a full phone or an e-mail from it. The
contact is the one field that keeps the full phone or e-mail (Regra 10, exception), so it is
validated strictly and discarded when it is anything else.
"""

from __future__ import annotations

import re

from sustenido_sdr.logging import mask_email, mask_phone

SUMMARY_MAX_CHARS = 300
REMOVED_MARK = "[removido]"
EMPTY_SUMMARY_TEXT = "Resumo não informado."
ELLIPSIS = "…"
EMAIL_MAX_CHARS = 254
CPF_DIGITS = 11
BRAZIL_COUNTRY_CODE = "55"
# Phone digit counts once the country code is removed: the local number (a mobile starts with 9,
# a landline from 2 to 5), with or without the 2-digit area code in front.
MOBILE_LENGTH = 9
LANDLINE_LENGTH = 8
AREA_AND_MOBILE_LENGTH = 11
AREA_AND_LANDLINE_LENGTH = 10
WITH_COUNTRY_CODE_LENGTHS = (12, 13)

# A protocol must survive untouched: its 8 date digits plus the sequence read as a card or phone.
_PROTOCOL_RE = re.compile(r"(?<!\w)ENC-[0-9]{8}-[0-9]{4}(?![0-9])")
# Keyword, optional `:`, `=`, `é` or `eh`, then the next chunk without spaces. Trailing
# punctuation stays outside the removed value.
_PASSWORD_RE = re.compile(
    r"(?<!\w)(?P<keyword>senha|password|pin|cvv|cvc|código de segurança)(?!\w)"
    r"(?P<separator>\s*[:=]\s*|\s+(?:é|eh)\s+|\s+)"
    r"(?P<value>[^\s.,;:!?]\S*)",
    re.IGNORECASE,
)
_TRAILING_PUNCTUATION_RE = re.compile(r"[.,;:!?]+$")
# 13 to 19 digits, at most one space, hyphen or dot between two digits, no digit glued around.
_CARD_RE = re.compile(r"(?<![0-9])[0-9](?:[ .-]?[0-9]){12,18}(?![0-9])")
_CPF_RE = re.compile(r"(?<![0-9])(?:[0-9]{3}\.[0-9]{3}\.[0-9]{3}-[0-9]{2}|[0-9]{11})(?![0-9])")
_EMAIL_CONTACT_RE = re.compile(
    r"[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
)
_PHONE_CHARS_RE = re.compile(r"[0-9\s()\-.+]+")


def _remove_password(match: re.Match[str]) -> str:
    value = match["value"]
    trailing = _TRAILING_PUNCTUATION_RE.search(value)
    tail = trailing.group(0) if trailing else ""
    return f"{match['keyword']}{match['separator']}{REMOVED_MARK}{tail}"


def _sanitize_segment(segment: str) -> str:
    segment = _PASSWORD_RE.sub(_remove_password, segment)
    segment = _CARD_RE.sub(REMOVED_MARK, segment)
    segment = _CPF_RE.sub(REMOVED_MARK, segment)
    return mask_email(mask_phone(segment))


def sanitize_summary(text: str) -> str:
    """Clean the summary, then collapse spaces and cut it to 300 characters.

    Cleaning comes before the cut: cutting first could leave a slice of a card number that no
    longer looks like one. Protocols cited in the text are kept as they are.
    """
    pieces: list[str] = []
    position = 0
    for protocol in _PROTOCOL_RE.finditer(text):
        pieces.append(_sanitize_segment(text[position : protocol.start()]))
        pieces.append(protocol.group(0))
        position = protocol.end()
    pieces.append(_sanitize_segment(text[position:]))
    cleaned = " ".join("".join(pieces).split())
    if not cleaned:
        return EMPTY_SUMMARY_TEXT
    if len(cleaned) > SUMMARY_MAX_CHARS:
        return cleaned[: SUMMARY_MAX_CHARS - 1] + ELLIPSIS
    return cleaned


def _is_valid_cpf(digits: str) -> bool:
    """CPF check digits; sequences of one repeated digit are not valid."""
    if len(digits) != CPF_DIGITS or len(set(digits)) == 1:
        return False
    for size in (9, 10):
        weights = range(size + 1, 1, -1)
        total = sum(int(d) * w for d, w in zip(digits[:size], weights, strict=True))
        check = (total * 10) % 11 % 10
        if check != int(digits[size]):
            return False
    return True


def _format_phone(digits: str) -> str | None:
    """The stored form of Brazilian phone digits (country code removed), or None."""
    area = ""
    if len(digits) in (AREA_AND_MOBILE_LENGTH, AREA_AND_LANDLINE_LENGTH):
        area, digits = digits[:2], digits[2:]
        # Area codes run from 11 to 99: no zero in either position.
        if "0" in area:
            return None
    if len(digits) == MOBILE_LENGTH:
        valid = digits[0] == "9"
    elif len(digits) == LANDLINE_LENGTH:
        valid = digits[0] in "2345"
    else:
        return None
    if not valid:
        return None
    local = f"{digits[:-4]}-{digits[-4:]}"
    return f"({area}) {local}" if area else local


def normalize_contact(text: str) -> str | None:
    """A valid phone or e-mail in its stored form, or None (discard; never raises).

    E-mails are lowercased. A phone is formatted as `(67) 99789-0123`. Eleven digits that form a
    valid CPF are refused even with a mobile shape, and anything else is discarded.
    """
    contact = text.strip()
    if "@" in contact:
        if len(contact) <= EMAIL_MAX_CHARS and _EMAIL_CONTACT_RE.fullmatch(contact):
            return contact.lower()
        return None
    if not contact or not _PHONE_CHARS_RE.fullmatch(contact):
        return None
    digits = re.sub(r"[^0-9]", "", contact)
    if len(digits) in WITH_COUNTRY_CODE_LENGTHS and digits.startswith(BRAZIL_COUNTRY_CODE):
        digits = digits[len(BRAZIL_COUNTRY_CODE) :]
    if _is_valid_cpf(digits):
        return None
    return _format_phone(digits)
