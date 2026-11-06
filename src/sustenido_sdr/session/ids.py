"""Session IDs: issuing and the two validation steps (PRD §6 F11; Regra 15).

Nothing here touches the disk. "Issued by the server" is checked by the store: the shape of an
issued ID (`has_issued_shape`) plus the existence of the session file.
"""

from __future__ import annotations

import re
import secrets

SESSION_ID_LENGTH = 10
# Lower-case Crockford base32 (no `i`, `l`, `o`, `u`); the PRD example `k3f9a2x7qm` has a `9`,
# which the RFC 4648 alphabet lacks (F11 spec §3).
SESSION_ID_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
SESSION_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{6,64}")

_ISSUED_CHARACTERS = frozenset(SESSION_ID_ALPHABET)


def new_session_id() -> str:
    """A random ID of `SESSION_ID_LENGTH` characters, drawn with a cryptographic source."""
    return "".join(secrets.choice(SESSION_ID_ALPHABET) for _ in range(SESSION_ID_LENGTH))


def is_well_formed(value: str) -> bool:
    """Step 1: the PRD format `^[A-Za-z0-9_-]{6,64}$` (a full match: no trailing newline)."""
    return SESSION_ID_PATTERN.fullmatch(value) is not None


def has_issued_shape(value: str) -> bool:
    """Step 2, part 1: the length and alphabet of an issued ID (case-sensitive).

    The comparison is exact on purpose: on Windows `K3F9A2X7QM.json` would open `k3f9a2x7qm.json`.
    """
    return len(value) == SESSION_ID_LENGTH and all(c in _ISSUED_CHARACTERS for c in value)
