"""Phone normalization (F02 spec §6, Suposição 11). Never logs the number (Regras 10 and 11)."""

from __future__ import annotations

import re

COUNTRY_CODE = "55"
TRUNK_PREFIX = "0"
FULL_NUMBER_DIGITS = 11  # area code + mobile number
LOCAL_NUMBER_DIGITS = 9  # mobile number without area code
WITH_COUNTRY_DIGITS = 13
WITH_TRUNK_DIGITS = 12

_NON_DIGITS = re.compile(r"[^0-9]")


def normalize_phone(raw: str) -> str | None:
    """Digits only, without `55` (13 digits) or the trunk `0` (12 digits).

    The result has 11 digits (area code and mobile number) or 9 (mobile number alone); any other
    length has no normalized form.
    """
    digits = _NON_DIGITS.sub("", raw)
    if len(digits) == WITH_COUNTRY_DIGITS and digits.startswith(COUNTRY_CODE):
        digits = digits[len(COUNTRY_CODE) :]
    elif len(digits) == WITH_TRUNK_DIGITS and digits.startswith(TRUNK_PREFIX):
        digits = digits[len(TRUNK_PREFIX) :]
    if len(digits) in (FULL_NUMBER_DIGITS, LOCAL_NUMBER_DIGITS):
        return digits
    return None


def phones_match(registered: str | None, informed: str | None) -> bool:
    """`registered` is a normalized customer phone; `informed` the normalized phone given.

    With 11 digits everything is compared; with 9 the registered phone's last 9 are compared.
    """
    if registered is None or informed is None:
        return False
    if len(informed) == FULL_NUMBER_DIGITS:
        return registered == informed
    return registered[-LOCAL_NUMBER_DIGITS:] == informed
