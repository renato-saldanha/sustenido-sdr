"""Sanitization of the handoff summary and contact (PRD section 6 F10; Regra 16).

The summary comes from the orchestration (F05) and may carry whatever the customer typed, so the
file never receives a CPF, a card number, a password, a full phone or an e-mail from it. The
contact is the one field that keeps the full phone or e-mail (Regra 10, exception), so it is
validated strictly and discarded when it is anything else.
"""

from __future__ import annotations

import re

from sustenido_sdr.handoff.models import SUMMARY_MAX_CHARS
from sustenido_sdr.logging import mask_email, mask_phone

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
# A password keyword is a trigger: everything after it up to the end of the sentence is the value
# (the customer may write "minha senha foi abc12345 ok" or a quoted phrase with spaces).
_PASSWORD_KEYWORD_RE = re.compile(
    r"(?<!\w)(?:senha|password|pin|cvv|cvc|c[óo]digo\s+de\s+seguran[çc]a)(?!\w)",
    re.IGNORECASE,
)
# End of sentence: a newline, or . ! ? followed by a space or the end of the text.
_SENTENCE_END_RE = re.compile(r"\n|[.!?]+(?=\s|$)")
# Kept in front of the mark so the summary still reads "senha: [removido]" or "pin é [removido]".
_PASSWORD_LEAD_RE = re.compile(r"\s*(?:[:=]\s*|(?:é|eh)\s+)?", re.IGNORECASE)
# Connectors between two keywords ("senha abc123 e o cvv 987") stay outside the first value.
_CONNECTORS_TAIL_RE = re.compile(
    r"(?:\s+(?:e|ou|o|a|meu|minha|também|tambem|do|da|de))*\s*$", re.IGNORECASE
)
_TRAILING_CHARS = " \t\r\n.,;:!?"
_CLAUSE_PUNCTUATION = ",;:.!?"
_DIGIT_RUN_RE = re.compile(r"[0-9]+")
# Digit runs split only by this are one number written with odd separators ("4111 - 1111").
_NUMBER_SEPARATOR_RE = re.compile(r"[ .-]{1,3}")
CARD_MIN_DIGITS = 13
CARD_MAX_DIGITS = 19
# A CPF written in groups has at most this many groups, none with a single digit.
CPF_MAX_GROUPS = 4
CPF_MIN_GROUP_DIGITS = 2
CPF_FIRST_GROUP_DIGITS = 3
_EMAIL_CONTACT_RE = re.compile(
    r"[\w.%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}",
)
_PHONE_CHARS_RE = re.compile(r"[0-9\s()\-.+]+")


def _remove_passwords(segment: str) -> str:
    """Replace what follows each password keyword, up to the end of its sentence."""
    pieces: list[str] = []
    position = 0
    while True:
        keyword = _PASSWORD_KEYWORD_RE.search(segment, position)
        if keyword is None:
            break
        pieces.append(segment[position : keyword.end()])
        start = keyword.end()
        sentence_end = _SENTENCE_END_RE.search(segment, start)
        end = sentence_end.start() if sentence_end else len(segment)
        following = _PASSWORD_KEYWORD_RE.search(segment, start, end)
        if following is not None:
            end = following.start()
        region = segment[start:end]
        pieces.append(_replace_password_value(region, has_following_keyword=following is not None))
        position = end
    pieces.append(segment[position:])
    return "".join(pieces)


def _replace_password_value(region: str, *, has_following_keyword: bool) -> str:
    # Trailing spaces and punctuation (and, before another keyword, connectors such as " e o ")
    # are not part of the value and stay where they are.
    value_end = len(region.rstrip(_TRAILING_CHARS))
    if has_following_keyword:
        connectors = _CONNECTORS_TAIL_RE.search(region, 0, value_end)
        if connectors is not None:
            value_end = connectors.start()
    lead = _PASSWORD_LEAD_RE.match(region, 0, value_end)
    value_start = lead.end() if lead else 0
    if value_start >= value_end or region[value_start] in _CLAUSE_PUNCTUATION:
        # The keyword ended its clause ("esqueci minha senha, preciso trocar"): no value.
        return region
    return region[:value_start] + REMOVED_MARK + region[value_end:]


def _is_cpf_written_in_groups(groups: list[str]) -> bool:
    """Eleven digits split by separators: a CPF, unless they have the shape of a phone number."""
    if len(groups) == 1:
        return True
    if len(groups) > CPF_MAX_GROUPS or min(len(group) for group in groups) < CPF_MIN_GROUP_DIGITS:
        return False
    # A first group of 2 digits is an area code: a phone, unless the check digits say CPF.
    return len(groups[0]) >= CPF_FIRST_GROUP_DIGITS or _is_valid_cpf("".join(groups))


def _remove_card_and_cpf_numbers(segment: str) -> str:
    """Remove card (13 to 19 digits) and CPF (11 digits) numbers, whatever the separators.

    Digit runs split only by 1 to 3 spaces, hyphens or dots are read as one number, and the
    longest sequence of groups that fits a card wins. A lone run of 12 or of 20+ digits is neither.
    """
    runs = list(_DIGIT_RUN_RE.finditer(segment))
    pieces: list[str] = []
    position = 0
    index = 0
    while index < len(runs):
        last = _last_run_of_sensitive_number(segment, runs, index)
        if last is None:
            index += 1
            continue
        pieces.append(segment[position : runs[index].start()])
        pieces.append(REMOVED_MARK)
        position = runs[last].end()
        index = last + 1
    pieces.append(segment[position:])
    return "".join(pieces)


def _last_run_of_sensitive_number(
    segment: str, runs: list[re.Match[str]], first: int
) -> int | None:
    """The index of the last digit run of a card or CPF that starts at `first`, or None."""
    total = len(runs[first].group(0))
    card_last: int | None = None
    cpf_last: int | None = None
    current = first
    while True:
        if CARD_MIN_DIGITS <= total <= CARD_MAX_DIGITS:
            card_last = current
        if total == CPF_DIGITS:
            cpf_last = current
        if current + 1 >= len(runs) or total >= CARD_MAX_DIGITS:
            break
        gap = segment[runs[current].end() : runs[current + 1].start()]
        if not _NUMBER_SEPARATOR_RE.fullmatch(gap):
            break
        current += 1
        total += len(runs[current].group(0))
    if card_last is not None:
        return card_last
    if cpf_last is not None:
        groups = [match.group(0) for match in runs[first : cpf_last + 1]]
        if _is_cpf_written_in_groups(groups):
            return cpf_last
    return None


def _sanitize_segment(segment: str) -> str:
    segment = _remove_passwords(segment)
    segment = _remove_card_and_cpf_numbers(segment)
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
