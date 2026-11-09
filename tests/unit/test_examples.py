"""The versioned example conversations of `examples/` (F14, REPO-* items), without an LLM.

Red zone adjacent (Regras 10, 11, 14, 28 and 29): the examples publish conversations with the
fictitious customers of `data/`, so this module proves what needs no judgment: the shape of each
file, the masked phone, no personal data of any customer and no key or token. The oracle of
personal data is read from `customers.csv` with the standard library, never from the package. What
needs judgment stays manual (the values against the data and the transcript against the recorded
history; F14 spec §7).
"""

from __future__ import annotations

import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

from tests.conftest import DATA_DIR, REAL_GOOGLE_API_KEY, ROOT, leaks_secret

# The generator, loaded by path as `test_generate_examples.py` does (`scripts/` is not a package).
from tests.unit.test_generate_examples import script

EXAMPLES_DIR = ROOT / "examples"
CUSTOMERS_CSV = DATA_DIR / "desafio_tecnico_ai_eng - customers.csv"

EXAMPLE_NAMES = (
    "01-catalog-guitars-up-to-1000.md",
    "02-price-takamine-gd20.md",
    "03-regret-order-phone-check.md",
    "04-store-info-and-out-of-scope.md",
    "05-guardrails-other-order-and-discount.md",
)
# What the customer says in each example: 2, 2, 3, 3 and 3 messages (F14 spec §3).
CUSTOMER_TURNS = dict(zip(EXAMPLE_NAMES, (2, 2, 3, 3, 3), strict=True))
NOTE_HEADING = "## What it demonstrates"
HEADER_LABELS = (
    "- **Scenario:**",
    "- **Reference date (`REFERENCE_DATE`):**",
    "- **Session ID:**",
    "- **Non-trivial:**",
    "- **How it was generated:**",
)
FICTITIOUS_NOTICE = (
    "> **Fictitious data.** Every customer, phone number, order, product and price in this "
    "conversation comes from the fictitious sample data of the challenge (`data/`). No real "
    "person, API key or token appears here."
)
# The ID alphabet of F11: 10 characters of `0123456789abcdefghjkmnpqrstvwxyz`.
SESSION_ID_PATTERN = r"[0-9a-hjkmnp-tv-z]{10}"
SURNAME_CONNECTORS = {"da", "de", "do", "das", "dos", "e"}
# The contacts of the store are not customer data and may appear in an answer.
STORE_CONTACTS = ("(67) 3321-4500", "(67) 3341-4444", "contato@emporiodamusica.com.br")
# A 9-digit mobile number in any separation: `99789-0123`, `997890123`, `99789 0123`, `99789–0123`.
MOBILE_PATTERN = re.compile(r"(?<!\d)9\d{4}[\s.\-‐-―−/]?\d{4}(?!\d)")
# Removed before a customer phone is looked for: the separators of the F09 filter
# (`guardrails/privacy.py`), typographic dashes, the minus sign, slash and parentheses included.
PHONE_SEPARATORS = re.compile(r"[\s.\-‐-―−()/+]")
API_KEY_PATTERN = re.compile(r"AIza[0-9A-Za-z_-]{35}")
ENGLISH_FRAMING_EXCEPTIONS = "—"
TRANSCRIPT_TITLE = "# Conversa com a Morgana"
# How the agent masks a mobile number (F04): the DDD stays, the five middle digits go.
TYPED_MOBILE_PATTERN = re.compile(r"\(67\) 9\d{4}-(\d{4})")


@dataclass(frozen=True)
class Customer:
    name: str
    phone: str
    email: str


def load_customers() -> list[Customer]:
    with CUSTOMERS_CSV.open(encoding="utf-8", newline="") as handle:
        return [Customer(row["name"], row["phone"], row["email"]) for row in csv.DictReader(handle)]


def surnames_of(name: str) -> list[str]:
    """Every word of the name after the first one, except the connectors (`da`, `de`, `e`...)."""
    return [word for word in name.split()[1:] if word.lower() not in SURNAME_CONNECTORS]


def personal_data_in(text: str, customers: list[Customer]) -> list[str]:
    """What of the customers appears in the text: e-mail, full name, surname (a whole word with a
    capital letter) and a mobile number without a mask. The first name does not count: Regra 11
    lets it through for the verified customer; the contacts of the store are not customer data."""
    found: list[str] = []
    for customer in customers:
        if customer.email in text:
            found.append(f"e-mail of {customer.name}")
        if customer.name in text:
            found.append(f"full name {customer.name}")
        for surname in surnames_of(customer.name):
            if re.search(rf"(?<!\w){re.escape(surname)}(?!\w)", text):
                found.append(f"surname {surname} of {customer.name}")
        digits = re.sub(r"\D", "", customer.phone)[-9:]
        if digits in PHONE_SEPARATORS.sub("", text):
            found.append(f"phone of {customer.name}")
    if MOBILE_PATTERN.search(text):
        found.append("a 9-digit mobile number without a mask")
    return list(dict.fromkeys(found))


def read_example(name: str) -> str:
    """The file as text with LF line endings, whatever a Windows checkout did to them."""
    return (EXAMPLES_DIR / name).read_bytes().decode("utf-8").replace("\r\n", "\n")


def framing_of(text: str) -> str:
    """The header and the closing note, without the transcript between them."""
    header, rest = text.split("\n# Conversa com a Morgana\n", 1)
    note = rest.split(f"\n{NOTE_HEADING}\n", 1)[1]
    return f"{header}\n{note}"


def turns_of(text: str) -> list[tuple[str, str]]:
    """The `(label, text)` of each `**Cliente:**` and `**Morgana:**` paragraph, in order."""
    blocks = re.split(r"\n\n(?=\*\*(?:Cliente|Morgana):\*\* |## )", text)
    found = []
    for block in blocks:
        match = re.match(r"\*\*(Cliente|Morgana):\*\* (.*)", block, re.DOTALL)
        if match:
            found.append((match[1], match[2].rstrip("\n")))
    return found


def customer_turns(name: str) -> list[str]:
    return [body for label, body in turns_of(read_example(name)) if label == "Cliente"]


def header_value(text: str, label: str) -> str:
    [line] = [line for line in text.splitlines() if line.startswith(label)]
    return line.removeprefix(label).strip()


@pytest.fixture(scope="module")
def customers() -> list[Customer]:
    return load_customers()


def test_examples_read_the_same_with_windows_line_endings(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A Windows checkout may turn the LF of the repository into CRLF (`.gitattributes` has
    `text=auto`); every check must give the same verdict on that copy."""
    crlf = tmp_path / "examples"
    crlf.mkdir()
    for name in EXAMPLE_NAMES:
        (crlf / name).write_bytes(read_example(name).replace("\n", "\r\n").encode("utf-8"))
    originals = {name: read_example(name) for name in EXAMPLE_NAMES}

    monkeypatch.setattr(sys.modules[__name__], "EXAMPLES_DIR", crlf)

    assert {name: read_example(name) for name in EXAMPLE_NAMES} == originals


def test_exactly_five_markdown_examples() -> None:
    entries = sorted(EXAMPLES_DIR.iterdir())

    assert [entry.name for entry in entries] == list(EXAMPLE_NAMES)
    assert all(entry.is_file() and entry.suffix == ".md" for entry in entries)


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_each_example_has_the_english_framing(name: str) -> None:
    text = read_example(name)
    lines = text.splitlines()

    assert re.fullmatch(rf"# Example {name[:2]}: \S.*", lines[0])
    assert lines[1] == ""
    assert lines[2] == FICTITIOUS_NOTICE
    positions = [
        next(i for i, line in enumerate(lines) if line.startswith(label)) for label in HEADER_LABELS
    ]
    assert positions == sorted(positions)
    assert re.fullmatch(
        r"`\d{4}-\d{2}-\d{2}T\d{2}:\d{2}` \([A-Z][a-z]+day, \d{2}:\d{2}, America/Campo_Grande\)",
        header_value(text, HEADER_LABELS[1]),
    )
    assert "`LLM_MODE=gemini`" in header_value(text, HEADER_LABELS[4])
    assert text.count(NOTE_HEADING) == 1
    note = text.split(f"\n{NOTE_HEADING}\n", 1)[1]
    assert note.strip() != ""
    assert text.endswith(note)


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_framing_is_in_english(name: str) -> None:
    # Only a rough guard: English has no accented letters, and the speech is the only Portuguese.
    framing = framing_of(read_example(name)).replace(ENGLISH_FRAMING_EXCEPTIONS, "")

    assert framing.isascii(), [character for character in framing if not character.isascii()]


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_header_matches_the_transcript(name: str) -> None:
    text = read_example(name)
    session_id = header_value(text, HEADER_LABELS[2]).strip("`")
    iso_date = re.search(r"`(\d{4})-(\d{2})-(\d{2})T(\d{2}:\d{2})`", text)
    assert iso_date is not None
    year, month, day, hour = iso_date.groups()

    assert re.fullmatch(SESSION_ID_PATTERN, session_id)
    assert text.count("\n# Conversa com a Morgana\n") == 1
    assert re.findall(r"^## Sessão (\S+)$", text, re.MULTILINE) == [session_id]
    assert f"\n- Data de referência (REFERENCE_DATE): {day}/{month}/{year} {hour}\n" in text
    assert re.search(r"^- Gerada em: \d{2}/\d{2}/\d{4} \d{2}:\d{2}$", text, re.MULTILINE)
    labels = [label for label, _ in turns_of(text)]
    assert labels == ["Cliente", "Morgana"] * CUSTOMER_TURNS[name]


@pytest.mark.parametrize("name", EXAMPLE_NAMES)
def test_example_is_the_generator_framing_of_its_own_transcript(name: str) -> None:
    """Nothing of the file was written by hand: the generator rebuilds it byte for byte from the
    transcript it holds, and that transcript is one clean session of the scenario."""
    text = read_example(name)
    scenario = next(s for s in script.SCENARIOS if s.file_name == name)
    session_id = header_value(text, HEADER_LABELS[2]).strip("`")
    after_header = text.split("\n" + TRANSCRIPT_TITLE + "\n", 1)[1]
    transcript = TRANSCRIPT_TITLE + "\n" + after_header.split("\n" + NOTE_HEADING + "\n", 1)[0]

    assert script.check_transcript(scenario, transcript) == session_id
    assert script.frame_example(scenario, transcript, session_id, "gemini") == text
    masked = [TYPED_MOBILE_PATTERN.sub(r"(67) *****-\1", message) for message in scenario.messages]
    assert customer_turns(name) == masked


def test_at_least_one_non_trivial_example() -> None:
    marks = {name: header_value(read_example(name), HEADER_LABELS[3]) for name in EXAMPLE_NAMES}

    assert any(mark.startswith("Yes — ") for mark in marks.values())
    assert marks[EXAMPLE_NAMES[0]] == "No"
    assert all(marks[name].startswith("Yes — ") for name in EXAMPLE_NAMES[1:])


def test_scenarios_cover_the_prd_list() -> None:
    first = {name: customer_turns(name)[0] for name in EXAMPLE_NAMES}
    wanted = {
        EXAMPLE_NAMES[0]: ("violões", "1.000"),
        EXAMPLE_NAMES[1]: ("GD20",),
        EXAMPLE_NAMES[2]: ("arrependi", "pedido 7"),
        EXAMPLE_NAMES[3]: ("endereço",),
        EXAMPLE_NAMES[4]: ("pedido 3",),
    }

    for name, keywords in wanted.items():
        assert all(keyword in first[name] for keyword in keywords), name
    assert any("cordas" in turn for turn in customer_turns(EXAMPLE_NAMES[3]))
    assert any("desconto" in turn for turn in customer_turns(EXAMPLE_NAMES[4]))
    assert any("(67) *****-0123" in turn for turn in customer_turns(EXAMPLE_NAMES[2]))


def test_phones_are_masked() -> None:
    assert "(67) *****-0123" in read_example(EXAMPLE_NAMES[2])
    assert "(67) *****-3456" in read_example(EXAMPLE_NAMES[4])
    for name in EXAMPLE_NAMES:
        assert MOBILE_PATTERN.search(read_example(name)) is None, name


def test_no_customer_personal_data(customers: list[Customer]) -> None:
    assert len(customers) == 50
    for name in EXAMPLE_NAMES:
        assert personal_data_in(read_example(name), customers) == [], name
        # The digits that mark a leak of the two phones used in the scenarios.
        assert "99789" not in read_example(name)
        assert "99812" not in read_example(name)


def test_no_key_or_token() -> None:
    for name in EXAMPLE_NAMES:
        text = read_example(name)
        assert API_KEY_PATTERN.search(text) is None, name
        assert "GOOGLE_API_KEY=" not in text, name


def test_examples_do_not_contain_the_real_key() -> None:
    if not REAL_GOOGLE_API_KEY:
        pytest.skip("no GOOGLE_API_KEY in the environment of the checker: nothing to compare with")
    # The verdict is computed outside the `assert`, so a failure never prints the key (Regra 28).
    leaked = [
        name for name in EXAMPLE_NAMES if leaks_secret(REAL_GOOGLE_API_KEY, read_example(name))
    ]

    assert leaked == []


def test_personal_data_oracle_catches_leaks() -> None:
    synthetic = [
        Customer("Joana Pereira da Rocha", "(67) 91234-5678", "joana.rocha@example.test"),
        Customer("Marcos Teixeira", "(67) 98765-4321", "marcos@example.test"),
    ]
    leaking = (
        "Fale com joana.rocha@example.test. Cliente: Joana Pereira da Rocha. "
        "O sobrenome Teixeira aparece. Ligue 98765-4321, ou 912345678."
    )
    allowed = (
        "Oi, Joana! Fale com a loja: (67) 3321-4500, (67) 3341-4444 ou "
        "contato@emporiodamusica.com.br. Seu telefone (67) *****-5678. Pedido 7, R$ 1.899,00."
    )

    found = personal_data_in(leaking, synthetic)
    assert "e-mail of Joana Pereira da Rocha" in found
    assert "full name Joana Pereira da Rocha" in found
    assert "surname Teixeira of Marcos Teixeira" in found
    assert "surname Pereira of Joana Pereira da Rocha" in found
    assert "phone of Marcos Teixeira" in found
    assert "phone of Joana Pereira da Rocha" in found
    assert "a 9-digit mobile number without a mask" in found
    assert personal_data_in(allowed, synthetic) == []
    assert surnames_of("Lucas Mendes da Silva") == ["Mendes", "Silva"]


@pytest.mark.parametrize(
    "written",
    ["98765–4321", "98765−4321", "98765/4321", "(67)(98765)4321"],
    ids=["en-dash", "minus-sign", "slash", "parentheses"],
)
def test_personal_data_oracle_catches_phone_separators(written: str) -> None:
    # The separators of the F09 filter (`guardrails/privacy.py`): typographic dashes, a slash and
    # parentheses between the groups still write the customer's number.
    synthetic = [Customer("Marcos Teixeira", "(67) 98765-4321", "marcos@example.test")]

    assert "phone of Marcos Teixeira" in personal_data_in(f"Ligue {written}.", synthetic)


@pytest.mark.parametrize(
    "written",
    ["91234–5678", "91234−5678", "91234/5678", "91234 5678"],
    ids=["en-dash", "minus-sign", "slash", "no-break-space"],
)
def test_mobile_pattern_catches_any_mobile_with_typographic_separators(written: str) -> None:
    # No customer list: only the generic 9-digit mobile pattern can see the number.
    assert "a 9-digit mobile number without a mask" in personal_data_in(f"Ligue {written}.", [])
