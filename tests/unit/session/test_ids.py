"""Session IDs: issuing (SVC-SESSION-ID-01) and the two validation steps (-03 to -05)."""

from __future__ import annotations

import re
from pathlib import Path

from sustenido_sdr.session import ids
from sustenido_sdr.session.ids import (
    SESSION_ID_ALPHABET,
    SESSION_ID_LENGTH,
    has_issued_shape,
    is_well_formed,
    new_session_id,
)

# Oracle written by hand from the PRD and the F11 spec §3, not derived from the code.
ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
PRD_PATTERN = re.compile(r"^[A-Za-z0-9_-]{6,64}$")
SAMPLE = 2000


def test_alphabet_and_length_are_the_documented_ones() -> None:
    assert SESSION_ID_ALPHABET == ALPHABET
    assert len(set(ALPHABET)) == 32
    assert SESSION_ID_LENGTH == 10


def test_new_ids_are_unique_and_well_formed() -> None:
    generated = [new_session_id() for _ in range(SAMPLE)]
    assert len(set(generated)) == SAMPLE
    for session_id in generated:
        assert len(session_id) == 10
        assert set(session_id) <= set(ALPHABET)
        assert PRD_PATTERN.match(session_id)
        assert is_well_formed(session_id)
        assert has_issued_shape(session_id)


def test_new_ids_have_no_sequential_pattern() -> None:
    generated = [new_session_id() for _ in range(SAMPLE)]
    ascending = sum(1 for a, b in zip(generated, generated[1:], strict=False) if b > a)
    assert 0.40 <= ascending / (SAMPLE - 1) <= 0.60


def test_every_alphabet_char_appears_at_every_position() -> None:
    generated = [new_session_id() for _ in range(SAMPLE)]
    for position in range(10):
        assert {session_id[position] for session_id in generated} == set(ALPHABET)


def test_ids_come_from_a_cryptographic_source() -> None:
    source = Path(ids.__file__).read_text(encoding="utf-8")
    assert "import secrets" in source
    assert "import random" not in source


def test_well_formed_follows_the_prd_pattern() -> None:
    for good in ("abc123", "aaaaaa", "A_b-C9", "a" * 64, "k3f9a2x7qm"):
        assert is_well_formed(good), good
    for bad in ("abc12", "a" * 65, "../etc", "abc def1", "k3f9a2x7qm.json", "", "k3f9a2x7qm\n"):
        assert not is_well_formed(bad), repr(bad)


def test_issued_shape_is_exact_and_case_sensitive() -> None:
    assert has_issued_shape("k3f9a2x7qm")
    for other in ("aaaaaa", "K3F9A2X7QM", "k3f9a2x7q", "k3f9a2x7qmm", "k3f9a2x7qi", "k3f9a2x7q_"):
        assert not has_issued_shape(other), other
