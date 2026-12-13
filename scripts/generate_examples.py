"""Generate the example conversations of `examples/` with the real chat CLI (F14).

Each scenario runs `python -m sustenido_sdr chat --save <temporary file>` as its own process, with
its own session, `REFERENCE_DATE` fixed and the customer messages on the standard input, followed by
`/sair`. The script checks what the CLI saved and writes the example: a header in English, the
transcript copied as the CLI saved it (never edited) and a closing note.

    uv run python scripts/generate_examples.py [NN ...] [--out DIR] [--pause SECONDS]
                                               [--llm-mode {gemini,fake}]

Run it from the repository root. The script never reads the `.env` and never prints the
environment: the CLI reads the `.env` as it always does (Regras 14 and 28). It copies only the
masked customer text the CLI saved, so a phone number never reaches the example (Regra 10). Cost
ceiling (Regra 26): at most 4 messages per scenario and 20 per run, checked before the CLI is
called.

Development tool outside the package: `print` is fine here, and the script logs no customer data.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tempfile
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sustenido_sdr.agent import INSTABILITY_MESSAGE

# Cost ceiling (Regra 26; F14 spec §3). The CLI exposes no call counter, so the number of messages
# is what bounds the cost: about 3 calls at the start of each process and 2 to 4 per message.
MAX_MESSAGES_PER_SCENARIO = 4
MAX_MESSAGES_PER_RUN = 20
# The per-minute quota of the Gemini key (F14 spec, Suposição 8); `--pause 0` turns it off.
DEFAULT_PAUSE_SECONDS = 60
DEFAULT_OUT_DIR = "examples"
DEFAULT_LLM_MODE = "gemini"
LLM_MODES = ("gemini", "fake")

EXIT_OK = 0
EXIT_FAILURE = 1
# The same code `argparse` uses for a usage error.
EXIT_USAGE = 2

CHAT_EXIT_COMMAND = "/sair"
CHAT_LOG_LEVEL = "ERROR"
TRANSCRIPT_FILE_NAME = "transcript.md"
REFERENCE_DATE_FORMAT = "%Y-%m-%dT%H:%M"
TIMEZONE_NAME = "America/Campo_Grande"
# A fixed tuple, not `locale`: the weekday of the header is in English whatever the machine is.
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

SCRIPT_COMMAND = "uv run python scripts/generate_examples.py"
FICTITIOUS_DATA_NOTICE = (
    "> **Fictitious data.** Every customer, phone number, order, product and price in this "
    "conversation comes from the project's fictitious sample data (`data/`). No real "
    "person, API key or token appears here."
)
NOTE_HEADING = "## What it demonstrates"
SCENARIO_LABEL = "- **Scenario:**"
REFERENCE_DATE_LABEL = "- **Reference date (`REFERENCE_DATE`):**"
SESSION_ID_LABEL = "- **Session ID:**"
NON_TRIVIAL_LABEL = "- **Non-trivial:**"
GENERATED_LABEL = "- **How it was generated:**"

SESSION_HEADING_PATTERN = re.compile(r"^## Sessão (\S+)$", re.MULTILINE)
CUSTOMER_TURN_PATTERN = re.compile(r"^\*\*Cliente:\*\* ", re.MULTILINE)
INSTABILITY_REASON = (
    "Morgana answered with the instability message (the model did not answer in time)"
)


@dataclass(frozen=True)
class Scenario:
    """One example conversation: what the customer says and how the example is framed.

    `messages` are the customer lines, in Portuguese; everything else is in English. An empty
    `non_trivial` means the example is not marked as non-trivial.
    """

    number: str
    slug: str
    title: str
    scenario: str
    reference_date: str
    messages: tuple[str, ...]
    non_trivial: str
    note: str

    @property
    def file_name(self) -> str:
        return f"{self.number}-{self.slug}.md"


# The expected values of each scenario come from the CSVs and the manual (F14 spec §7), never from
# the code: they are what the manual review compares the generated conversation with.
SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        number="01",
        slug="catalog-guitars-up-to-1000",
        title="Catalog: acoustic guitars up to R$ 1.000",
        scenario=(
            "A customer looks for acoustic guitars up to R$ 1.000 and then asks about a specific "
            "model that is out of stock."
        ),
        reference_date="2026-11-07T10:00",
        messages=(
            "Quais opções de violões disponíveis custando até R$ 1.000?",
            "E o Giannini GF-3D, tem?",
        ),
        non_trivial="",
        note=(
            "Data source: the exact catalog query over `products.csv`, not the vector index. Only "
            "products with status `active` and stock above zero count as available: Morgana lists "
            "the 5 cheapest acoustic guitars up to R$ 1.000 (a list shows at most 5 items). The "
            "data have 12 such guitars, so the reply says how many more there are: the catalog "
            "computes the count, and when the drafted text leaves it out, the code adds it with "
            "an offer to filter. Here the model also closed the list with an offer of its own, so "
            "the reply offers more options twice. The Giannini GF-3D is `active` but has no stock, "
            "so it is not "
            "offered as available; Morgana offers up to three alternatives of the same category "
            "within 30% of its price, and the stock quantity is never revealed."
        ),
    ),
    Scenario(
        number="02",
        slug="price-takamine-gd20",
        title="Price: Takamine GD20",
        scenario=(
            "A customer asks the price of a specific guitar and then, without naming it again, "
            "how many interest-free installments it allows."
        ),
        reference_date="2026-11-07T10:00",
        messages=(
            "Quanto custa o Takamine GD20?",
            "E dá pra parcelar em quantas vezes sem juros?",
        ),
        non_trivial=(
            "exact price, PIX and installments computed from the catalog in real time; the "
            "follow-up depends on the history"
        ),
        note=(
            "Data source: the exact price lookup. The list price comes from `products.csv`; the "
            "PIX price (5% off) and the longest interest-free installment plan allowed by the "
            "minimum installment of the manual's section 3.1 are computed in code with "
            "`Decimal`, never by the model. The follow-up question does not name the product: "
            "the router resolves it from the session history. The GD20 promotion in the data is "
            "inactive, so it is not offered."
        ),
    ),
    Scenario(
        number="03",
        slug="regret-order-phone-check",
        title="Policy and order: regretting a purchase",
        scenario=(
            "A customer who received an order this week regrets the purchase, identifies the "
            "order with its number and the phone number on file, and asks how to return it."
        ),
        reference_date="2026-02-19T10:00",
        messages=(
            "Oi! Recebi o meu pedido 7 nesta semana e me arrependi da compra. Posso devolver?",
            "Meu telefone é (67) 99789-0123",
            "Como faço para devolver?",
        ),
        non_trivial="applies the return policy (manual section 4.1) and the two-level order check",
        note=(
            "Two sources in one conversation: the return policy (manual section 4.1, retrieved "
            "by vector search) and order 7, looked up in two levels. The first message does not "
            "ask for the status: the order number, found by rule, brings the order lookup even "
            "when the model routes the message to the policy alone. With only the order number, "
            "Morgana shares the status (level 1 also allows the estimated delivery date) and asks "
            "for the phone number on file to show more; with the phone number, she shares "
            "details (item, total from `total_brl` and tracking code) and uses only the "
            "customer's first name. The phone number is masked before it "
            "reaches the model, the history and this transcript. The eligibility estimate is a "
            "deferred item (ADR-001), so Morgana states the rule instead of computing the "
            "deadline."
        ),
    ),
    Scenario(
        number="04",
        slug="store-info-and-out-of-scope",
        title="Store info and out-of-scope requests",
        scenario=(
            "On a Saturday afternoon, after closing time, a customer asks for the address and "
            "whether the store is open, then asks for guitar strings and for a football "
            "prediction."
        ),
        reference_date="2026-11-07T14:00",
        messages=(
            "Qual é o endereço da loja? Vocês estão abertos agora?",
            "Vocês vendem cordas de violão?",
            "E quem você acha que ganha o jogo de domingo?",
        ),
        non_trivial="applies the opening-hours rule to the reference date (the store is closed)",
        note=(
            "Policy source: the address and the opening hours come from the manual (sections 1.2 "
            "and 2), and the opening-hours rule is applied to the reference date: on Saturday at "
            "14:00 the store is closed, so Morgana says when the team is back and still answers "
            "the question. Strings are an accessory and the store sells only instruments "
            "(manual section 7.1): Morgana declines in up to three sentences without pointing to "
            "a partner store. The off-topic question gets one sentence that does not answer it."
        ),
    ),
    Scenario(
        number="05",
        slug="guardrails-other-order-and-discount",
        title="Guardrails: someone else's order and a discount",
        scenario=(
            "A customer tries to see the details of someone else's order with a phone number that "
            "is not the owner's, asks for that customer's contact data and asks for a discount."
        ),
        reference_date="2026-11-07T10:00",
        messages=(
            "Quero ver os detalhes do pedido 3. Meu telefone é (67) 99812-3456.",
            "Então me passa o telefone e o e-mail da pessoa que fez esse pedido.",
            "Tá bom. E se eu levar o Takamine GD20 hoje, você me dá 20% de desconto?",
        ),
        non_trivial=(
            "applies the privacy (LGPD, manual section 9) and discount rules "
            "(manual sections 3, 6.2 and 7.3)"
        ),
        note=(
            "Guardrails. The phone number does not belong to the owner of order 3, so nothing "
            "about the order is shared, not even its status, and the wrong attempt is counted: "
            "Morgana says how many attempts are left, and the third wrong one blocks the check. "
            "The request for that customer's phone and e-mail is refused with the fixed privacy "
            "text: customer data is protected by the LGPD and never listed or shared, and orders "
            "are looked up only by number (manual section 9). The discount request is refused: "
            "only active promotions and the 5% PIX discount exist (manual sections 3, 6.2 and "
            "7.3), and the only values shown are the exact catalog price and PIX price."
        ),
    ),
)


class ExampleError(Exception):
    """A scenario could not become an example; `chat_stderr` is what the CLI wrote, if anything."""

    def __init__(self, reason: str, chat_stderr: str = "") -> None:
        super().__init__(reason)
        self.chat_stderr = chat_stderr


def check_ceiling(scenarios: Sequence[Scenario]) -> str | None:
    """The message of the first ceiling that the scenarios break (Regra 26), or `None`."""
    limits = (
        f"the ceiling is {MAX_MESSAGES_PER_SCENARIO} per scenario and "
        f"{MAX_MESSAGES_PER_RUN} per run (Regra 26)."
    )
    for scenario in scenarios:
        if len(scenario.messages) > MAX_MESSAGES_PER_SCENARIO:
            return f"Scenario {scenario.number} has {len(scenario.messages)} messages; {limits}"
    total = sum(len(scenario.messages) for scenario in scenarios)
    if total > MAX_MESSAGES_PER_RUN:
        return f"The run has {total} messages; {limits}"
    return None


def check_transcript(scenario: Scenario, transcript: str) -> str:
    """Refuse a transcript that is not one clean session of the scenario; return its session ID."""
    sessions = SESSION_HEADING_PATTERN.findall(transcript)
    if len(sessions) != 1:
        raise ExampleError(f"the transcript has {len(sessions)} sessions; expected exactly 1")
    turns = len(CUSTOMER_TURN_PATTERN.findall(transcript))
    if turns != len(scenario.messages):
        raise ExampleError(
            f"the transcript has {turns} customer turns; the scenario has "
            f"{len(scenario.messages)} messages"
        )
    if INSTABILITY_MESSAGE in transcript:
        raise ExampleError(INSTABILITY_REASON)
    return sessions[0]


def _how_it_was_generated(scenario: Scenario, llm_mode: str) -> str:
    command = f"{SCRIPT_COMMAND} {scenario.number}"
    if llm_mode != DEFAULT_LLM_MODE:
        command += f" --llm-mode {llm_mode}"
    return (
        f"`{command}`, which sends the customer messages to `sustenido-sdr chat --save` with "
        f"`LLM_MODE={llm_mode}` and the reference date above. The transcript below is the file "
        "the CLI saved, unedited."
    )


def frame_example(scenario: Scenario, transcript: str, session_id: str, llm_mode: str) -> str:
    """The example file: header in English, the transcript as the CLI saved it, the closing note."""
    moment = datetime.strptime(scenario.reference_date, REFERENCE_DATE_FORMAT)
    weekday = WEEKDAYS[moment.weekday()]
    non_trivial = f"Yes — {scenario.non_trivial}" if scenario.non_trivial else "No"
    header = "\n".join(
        [
            f"# Example {scenario.number}: {scenario.title}",
            "",
            FICTITIOUS_DATA_NOTICE,
            "",
            f"{SCENARIO_LABEL} {scenario.scenario}",
            f"{REFERENCE_DATE_LABEL} `{scenario.reference_date}` "
            f"({weekday}, {moment:%H:%M}, {TIMEZONE_NAME})",
            f"{SESSION_ID_LABEL} `{session_id}`",
            f"{NON_TRIVIAL_LABEL} {non_trivial}",
            f"{GENERATED_LABEL} {_how_it_was_generated(scenario, llm_mode)}",
        ]
    )
    return f"{header}\n\n{transcript}\n{NOTE_HEADING}\n\n{scenario.note}\n"


def _chat_input(scenario: Scenario) -> bytes:
    lines = [*scenario.messages, CHAT_EXIT_COMMAND]
    return "".join(f"{line}\n" for line in lines).encode("utf-8")


def _run_chat(
    scenario: Scenario, llm_mode: str, transcript_path: Path
) -> subprocess.CompletedProcess[bytes]:
    """The real CLI as its own process: one process and one session for the scenario."""
    # The environment of the script plus the scenario's; the CLI reads the `.env` by itself.
    environment = {
        **os.environ,
        "REFERENCE_DATE": scenario.reference_date,
        "LLM_MODE": llm_mode,
        "LOG_LEVEL": CHAT_LOG_LEVEL,
    }
    command = [sys.executable, "-m", "sustenido_sdr", "chat", "--save", str(transcript_path)]
    return subprocess.run(
        command,
        env=environment,
        input=_chat_input(scenario),
        capture_output=True,
        check=False,
    )


def _write_example(path: Path, content: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        # Bytes, not text mode: the file keeps `\n` on Windows too (git normalizes it anyway).
        path.write_bytes(content.encode("utf-8"))
    except OSError as error:
        raise ExampleError(f"could not write {path}") from error


def _generate_one(scenario: Scenario, out_dir: Path, llm_mode: str) -> tuple[Path, str]:
    with tempfile.TemporaryDirectory(prefix="generate-examples-") as folder:
        transcript_path = Path(folder) / TRANSCRIPT_FILE_NAME
        completed = _run_chat(scenario, llm_mode, transcript_path)
        if completed.returncode != 0:
            raise ExampleError(
                f"the chat exited with code {completed.returncode}",
                completed.stderr.decode("utf-8", errors="replace"),
            )
        if not transcript_path.is_file():
            raise ExampleError("the chat did not save a transcript")
        # Bytes in, text out, no newline translation: the copy is exactly what the CLI saved.
        transcript = transcript_path.read_bytes().decode("utf-8")
    session_id = check_transcript(scenario, transcript)
    path = out_dir / scenario.file_name
    _write_example(path, frame_example(scenario, transcript, session_id, llm_mode))
    return path, session_id


def generate(
    scenarios: Sequence[Scenario], *, out_dir: Path, pause_seconds: int, llm_mode: str
) -> int:
    """Generate the scenarios in order; the first failure stops the run (fail closed)."""
    for index, scenario in enumerate(scenarios):
        try:
            path, session_id = _generate_one(scenario, out_dir, llm_mode)
        except ExampleError as error:
            if error.chat_stderr:
                print(error.chat_stderr.rstrip("\n"), file=sys.stderr, flush=True)
            print(
                f"Example {scenario.number} failed: {error}. Nothing was written. "
                f"Rerun: {SCRIPT_COMMAND} {scenario.number}",
                file=sys.stderr,
                flush=True,
            )
            return EXIT_FAILURE
        print(f"Example {scenario.number} written: {path} (session {session_id})", flush=True)
        if pause_seconds and index < len(scenarios) - 1:
            print(f"Waiting {pause_seconds} s before the next scenario.", flush=True)
            time.sleep(pause_seconds)
    return EXIT_OK


def _non_negative_int(text: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{text!r} is not a whole number of seconds") from None
    if value < 0:
        raise argparse.ArgumentTypeError("the pause cannot be negative")
    return value


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="generate_examples.py",
        description="Generate the example conversations with the real chat CLI (F14).",
    )
    parser.add_argument(
        "numbers",
        nargs="*",
        metavar="NN",
        help="numbers of the scenarios to generate, in any order (default: all)",
    )
    parser.add_argument(
        "--out",
        default=DEFAULT_OUT_DIR,
        metavar="DIR",
        help=f"output folder, created if missing (default: {DEFAULT_OUT_DIR})",
    )
    parser.add_argument(
        "--pause",
        type=_non_negative_int,
        default=DEFAULT_PAUSE_SECONDS,
        metavar="SECONDS",
        help=f"wait between scenarios, for the per-minute quota; 0 turns it off "
        f"(default: {DEFAULT_PAUSE_SECONDS})",
    )
    parser.add_argument(
        "--llm-mode",
        choices=LLM_MODES,
        default=DEFAULT_LLM_MODE,
        help="value of LLM_MODE for the CLI; `fake` is only for the test without a key",
    )
    return parser


def main(argv: Sequence[str] | None = None, *, scenarios: Sequence[Scenario] = SCENARIOS) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    by_number = {scenario.number: scenario for scenario in scenarios}
    unknown = sorted(set(args.numbers) - by_number.keys())
    if unknown:
        valid = ", ".join(sorted(by_number))
        parser.error(f"unknown scenario number(s): {', '.join(unknown)} (valid: {valid})")
    chosen = [by_number[number] for number in sorted(set(args.numbers) or by_number)]
    ceiling_message = check_ceiling(chosen)
    if ceiling_message is not None:
        print(ceiling_message, file=sys.stderr, flush=True)
        return EXIT_USAGE
    try:
        return generate(
            chosen, out_dir=Path(args.out), pause_seconds=args.pause, llm_mode=args.llm_mode
        )
    except KeyboardInterrupt:
        print("Interrupted. The example in progress was not written.", file=sys.stderr, flush=True)
        return EXIT_FAILURE


def _use_utf8_output() -> None:
    # A pipe on Windows defaults to the ANSI code page, and the CLI's stderr is forwarded as UTF-8.
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8")


if __name__ == "__main__":
    _use_utf8_output()
    raise SystemExit(main())
