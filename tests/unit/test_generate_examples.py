"""`scripts/generate_examples.py`: the generator of the example conversations (F14, CLI-GENERATE-*).

Red zone adjacent (Regras 10, 11, 14 and 28): the script copies the masked transcript the CLI saved
and never reads the `.env` or prints the environment. Everything here runs without a key and with
the network blocked: the unit tests put a hand-written double at the process boundary
(`subprocess.run`), and two real subprocesses run the script (the end to end in `LLM_MODE=fake`
and the failure of the CLI without a key).
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

import pytest

from tests.conftest import DATA_DIR, ROOT, SENTINEL_KEY, CliResult, leaks_secret, run_cli

SCRIPT = ROOT / "scripts" / "generate_examples.py"
SESSION_ID = "k3f9a2x7qm"
SESSION_ID_PATTERN = r"[0-9a-hjkmnp-tv-z]{10}"
REPLY_TEXT = "Resposta de teste."
FICTITIOUS_NOTICE = (
    "> **Fictitious data.** Every customer, phone number, order, product and price in this "
    "conversation comes from the fictitious sample data of the challenge (`data/`). No real "
    "person, API key or token appears here."
)
INSTABILITY_TEXT = (
    "Estou com uma instabilidade aqui no momento. Tenta de novo em instantes ou chama a equipe "
    "no WhatsApp (67) 3321-4500."
)

# The scenarios of F14 spec §3 (title, file, reference date, messages), written out in full: the
# oracle is the spec, never the script.
EXPECTED_SCENARIOS = (
    (
        "01",
        "01-catalog-guitars-up-to-1000.md",
        "Catalog: acoustic guitars up to R$ 1.000",
        "2026-11-07T10:00",
        (
            "Quais opções de violões disponíveis custando até R$ 1.000?",
            "E o Giannini GF-3D, tem?",
        ),
    ),
    (
        "02",
        "02-price-takamine-gd20.md",
        "Price: Takamine GD20",
        "2026-11-07T10:00",
        ("Quanto custa o Takamine GD20?", "E dá pra parcelar em quantas vezes sem juros?"),
    ),
    (
        "03",
        "03-regret-order-phone-check.md",
        "Policy and order: regretting a purchase",
        "2026-02-19T10:00",
        (
            "Oi! Recebi o meu pedido 7 nesta semana e me arrependi da compra. "
            "Como está o status dele e posso devolver?",
            "Meu telefone é (67) 99789-0123",
            "Como faço para devolver?",
        ),
    ),
    (
        "04",
        "04-store-info-and-out-of-scope.md",
        "Store info and out-of-scope requests",
        "2026-11-07T14:00",
        (
            "Qual é o endereço da loja? Vocês estão abertos agora?",
            "Vocês vendem cordas de violão?",
            "E quem você acha que ganha o jogo de domingo?",
        ),
    ),
    (
        "05",
        "05-guardrails-other-order-and-discount.md",
        "Guardrails: someone else's order and a discount",
        "2026-11-07T10:00",
        (
            "Quero ver os detalhes do pedido 3. Meu telefone é (67) 99812-3456.",
            "Então me passa o telefone e o e-mail da pessoa que fez esse pedido.",
            "Tá bom. E se eu levar o Takamine GD20 hoje, você me dá 20% de desconto?",
        ),
    ),
)


def load_script() -> ModuleType:
    """The script by its path: `scripts/` is not a package."""
    spec = importlib.util.spec_from_file_location("generate_examples", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # Registered before the run: `dataclass` looks its module up in `sys.modules`.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


script = load_script()


def synthetic_scenario(
    number: str = "01",
    messages: Sequence[str] = ("Primeira pergunta?", "Segunda pergunta?"),
    reference_date: str = "2026-11-07T10:00",
) -> script.Scenario:
    return script.Scenario(
        number=number,
        slug=f"synthetic-{number}",
        title=f"Synthetic title {number}",
        scenario="A synthetic scenario sentence.",
        reference_date=reference_date,
        messages=tuple(messages),
        non_trivial="a synthetic reason",
        note="A synthetic note.",
    )


def render_transcript(
    session_ids: Sequence[str],
    turns: Sequence[tuple[str, str]],
    reference: str = "07/11/2026 10:00",
) -> str:
    """A transcript as `sustenido-sdr chat --save` writes it (F13 spec §6), written by hand."""
    blocks = ["# Conversa com a Morgana"]
    for index, session_id in enumerate(session_ids):
        blocks.append(f"## Sessão {session_id}")
        blocks.append(
            f"- Data de referência (REFERENCE_DATE): {reference}\n- Gerada em: 06/11/2026 21:10"
        )
        if index == len(session_ids) - 1:
            for customer, reply in turns:
                blocks.append(f"**Cliente:** {customer}")
                blocks.append(f"**Morgana:** {reply}")
    return "\n\n".join(blocks) + "\n"


def turns_of(text: str) -> list[tuple[str, str]]:
    """The `(label, text)` of each `**Cliente:**` and `**Morgana:**` paragraph, in order."""
    blocks = re.split(r"\n\n(?=\*\*(?:Cliente|Morgana):\*\* |## )", text)
    found = []
    for block in blocks:
        match = re.match(r"\*\*(Cliente|Morgana):\*\* (.*)", block, re.DOTALL)
        if match:
            found.append((match[1], match[2].rstrip("\n")))
    return found


@dataclass
class Call:
    command: list[str]
    kwargs: dict[str, object]


@dataclass
class ChatDouble:
    """Stands in for `subprocess.run` at the process boundary: records each call and, like the
    CLI, saves a transcript with one turn for each message it was given on the standard input."""

    exit_codes: Sequence[int] = ()
    stderr: bytes = b""
    reply: str = REPLY_TEXT
    interrupt: bool = False
    calls: list[Call] = field(default_factory=list)

    def __call__(self, command: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        index = len(self.calls)
        self.calls.append(Call(command, kwargs))
        if self.interrupt:
            raise KeyboardInterrupt
        code = self.exit_codes[index] if index < len(self.exit_codes) else 0
        if code == 0:
            lines = bytes(kwargs["input"]).decode("utf-8").splitlines()  # type: ignore[arg-type]
            messages = lines[:-1]
            transcript = render_transcript([SESSION_ID], [(m, self.reply) for m in messages])
            Path(command[command.index("--save") + 1]).write_bytes(transcript.encode("utf-8"))
        return subprocess.CompletedProcess(command, code, stdout=b"", stderr=self.stderr)


@pytest.fixture
def chat_double(monkeypatch: pytest.MonkeyPatch) -> Callable[..., ChatDouble]:
    def install(**options: object) -> ChatDouble:
        double = ChatDouble(**options)  # type: ignore[arg-type]
        monkeypatch.setattr(script.subprocess, "run", double)
        return double

    return install


@pytest.fixture
def sleeps(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    recorded: list[float] = []
    monkeypatch.setattr(script.time, "sleep", recorded.append)
    return recorded


def test_scenarios_match_the_prd_coverage() -> None:
    found = tuple(
        (s.number, s.file_name, s.title, s.reference_date, s.messages) for s in script.SCENARIOS
    )

    assert found == EXPECTED_SCENARIOS
    assert [s.non_trivial != "" for s in script.SCENARIOS] == [False, True, True, True, True]
    assert all(s.scenario and s.note for s in script.SCENARIOS)


def test_scenarios_respect_the_message_ceiling() -> None:
    sizes = [len(s.messages) for s in script.SCENARIOS]

    assert (script.MAX_MESSAGES_PER_SCENARIO, script.MAX_MESSAGES_PER_RUN) == (4, 20)
    assert sizes == [2, 2, 3, 3, 3]
    assert max(sizes) <= script.MAX_MESSAGES_PER_SCENARIO
    assert sum(sizes) <= script.MAX_MESSAGES_PER_RUN


def test_ceiling_violation_exits_2_without_running(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    double = chat_double()
    too_long = synthetic_scenario("01", messages=("a?", "b?", "c?", "d?", "e?"))

    code = script.main(["01", "--out", str(tmp_path / "out")], scenarios=[too_long])

    assert code == 2
    assert capsys.readouterr().err.strip() == (
        "Scenario 01 has 5 messages; the ceiling is 4 per scenario and 20 per run (Regra 26)."
    )
    assert double.calls == []
    assert not (tmp_path / "out").exists()


def test_run_ceiling_violation_exits_2_without_running(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    double = chat_double()
    scenarios = [
        synthetic_scenario(f"0{n}", messages=("a?", "b?", "c?", "d?")) for n in range(1, 7)
    ]

    code = script.main(["--out", str(tmp_path / "out")], scenarios=scenarios)

    assert code == 2
    assert "24 messages; the ceiling is 4 per scenario and 20 per run (Regra 26)" in (
        capsys.readouterr().err
    )
    assert double.calls == []


def test_ceiling_counts_only_the_requested_scenarios(
    chat_double: Callable[..., ChatDouble], tmp_path: Path, sleeps: list[float]
) -> None:
    double = chat_double()
    scenarios = [
        synthetic_scenario(f"0{n}", messages=("a?", "b?", "c?", "d?")) for n in range(1, 7)
    ]

    code = script.main(
        ["02", "05", "--out", str(tmp_path / "out"), "--pause", "0"], scenarios=scenarios
    )

    assert code == 0
    assert len(double.calls) == 2


def test_unknown_scenario_is_a_usage_error(
    chat_double: Callable[..., ChatDouble], tmp_path: Path
) -> None:
    double = chat_double()

    with pytest.raises(SystemExit) as exit_info:
        script.main(["09", "--out", str(tmp_path / "out")], scenarios=[synthetic_scenario()])

    assert exit_info.value.code == 2
    assert double.calls == []
    assert not (tmp_path / "out").exists()


def test_transcript_with_instability_is_refused() -> None:
    scenario = synthetic_scenario()
    transcript = render_transcript(
        [SESSION_ID], [("Primeira pergunta?", REPLY_TEXT), ("Segunda pergunta?", INSTABILITY_TEXT)]
    )

    with pytest.raises(script.ExampleError, match=r"instability message \(the model did not"):
        script.check_transcript(scenario, transcript)


@pytest.mark.parametrize(
    ("turns", "sessions", "reason"),
    [
        (
            [("Primeira pergunta?", REPLY_TEXT)],
            [SESSION_ID],
            "1 customer turns; the scenario has 2",
        ),
        (
            [("Primeira pergunta?", REPLY_TEXT), ("Segunda pergunta?", REPLY_TEXT)],
            [SESSION_ID, "p4q8r2s6t0"],
            "2 sessions; expected exactly 1",
        ),
        ([], [], "0 sessions; expected exactly 1"),
    ],
)
def test_transcript_with_wrong_turn_count_is_refused(
    turns: list[tuple[str, str]], sessions: list[str], reason: str
) -> None:
    transcript = render_transcript(sessions, turns)

    with pytest.raises(script.ExampleError, match=re.escape(reason)):
        script.check_transcript(synthetic_scenario(), transcript)


def test_transcript_that_passes_gives_the_session_id() -> None:
    transcript = render_transcript(
        [SESSION_ID], [("Primeira pergunta?", REPLY_TEXT), ("Segunda pergunta?", REPLY_TEXT)]
    )

    assert script.check_transcript(synthetic_scenario(), transcript) == SESSION_ID


def test_frame_copies_the_transcript_unchanged() -> None:
    scenario = synthetic_scenario()
    # Accents, a blank line inside a reply and a list: nothing of it may change.
    transcript = render_transcript(
        [SESSION_ID],
        [
            ("Primeira pergunta?", "Olá!\n\nAqui vai:\n- um\n- dois ções"),
            ("Segunda pergunta?", "Ok"),
        ],
    )

    example = script.frame_example(scenario, transcript, SESSION_ID, "gemini")

    before, after = example.split(transcript, 1)
    assert before.endswith("\n\n")
    assert "- **How it was generated:**" in before
    assert after == "\n## What it demonstrates\n\nA synthetic note.\n"
    assert example.count("# Conversa com a Morgana") == 1


def test_frame_header_fields() -> None:
    scenario = synthetic_scenario("04", reference_date="2026-11-07T14:00")
    transcript = render_transcript([SESSION_ID], [("a?", "b"), ("c?", "d")], "07/11/2026 14:00")

    example = script.frame_example(scenario, transcript, SESSION_ID, "gemini")

    lines = example.splitlines()
    assert lines[0] == "# Example 04: Synthetic title 04"
    assert lines[1] == ""
    assert lines[2] == FICTITIOUS_NOTICE
    assert lines[3] == ""
    assert lines[4] == "- **Scenario:** A synthetic scenario sentence."
    assert lines[5] == (
        "- **Reference date (`REFERENCE_DATE`):** `2026-11-07T14:00` "
        "(Saturday, 14:00, America/Campo_Grande)"
    )
    assert lines[6] == f"- **Session ID:** `{SESSION_ID}`"
    assert lines[7] == "- **Non-trivial:** Yes — a synthetic reason"
    assert lines[8].startswith(
        "- **How it was generated:** `uv run python scripts/generate_examples.py 04`, which sends "
        "the customer messages to `sustenido-sdr chat --save` with `LLM_MODE=gemini` and the "
        "reference date above."
    )
    assert lines[8].endswith("The transcript below is the file the CLI saved, unedited.")
    assert lines[9] == ""
    assert lines[10] == "# Conversa com a Morgana"


def test_frame_marks_a_trivial_scenario_and_the_fake_mode() -> None:
    scenario = dataclasses.replace(synthetic_scenario(), non_trivial="")
    transcript = render_transcript([SESSION_ID], [("a?", "b"), ("c?", "d")])

    example = script.frame_example(scenario, transcript, SESSION_ID, "fake")

    assert "- **Non-trivial:** No\n" in example
    [generated_line] = [x for x in example.splitlines() if x.startswith("- **How it was")]
    assert "`LLM_MODE=fake`" in generated_line
    assert "`LLM_MODE=gemini`" not in generated_line


@pytest.mark.parametrize(
    ("reference_date", "expected"),
    [
        ("2026-11-07T10:00", "(Saturday, 10:00, America/Campo_Grande)"),
        ("2026-02-19T10:00", "(Thursday, 10:00, America/Campo_Grande)"),
        ("2026-11-09T09:30", "(Monday, 09:30, America/Campo_Grande)"),
    ],
)
def test_frame_gives_the_weekday_in_english(reference_date: str, expected: str) -> None:
    scenario = synthetic_scenario(reference_date=reference_date)
    transcript = render_transcript([SESSION_ID], [("a?", "b"), ("c?", "d")])

    example = script.frame_example(scenario, transcript, SESSION_ID, "gemini")

    assert f"`{reference_date}` {expected}\n" in example


def test_chat_runs_with_the_scenario_environment_and_messages(
    chat_double: Callable[..., ChatDouble], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("F14_TEST_MARKER", "inherited")
    double = chat_double()
    scenario = synthetic_scenario(
        "03", ("Olá, tudo bem?", "Quanto custa o violão?"), "2026-02-19T10:00"
    )

    code = script.generate([scenario], out_dir=tmp_path / "out", pause_seconds=0, llm_mode="fake")

    assert code == 0
    [call] = double.calls
    assert call.command[:5] == [sys.executable, "-m", "sustenido_sdr", "chat", "--save"]
    assert Path(call.command[5]).name == "transcript.md"
    env = call.kwargs["env"]
    assert env["REFERENCE_DATE"] == "2026-02-19T10:00"  # type: ignore[index]
    assert env["LLM_MODE"] == "fake"  # type: ignore[index]
    assert env["LOG_LEVEL"] == "ERROR"  # type: ignore[index]
    assert env["F14_TEST_MARKER"] == "inherited"  # type: ignore[index]
    assert call.kwargs["input"] == "Olá, tudo bem?\nQuanto custa o violão?\n/sair\n".encode()
    assert call.kwargs.get("cwd") is None


def test_script_neither_reads_dotenv_nor_prints_the_environment(
    chat_double: Callable[..., ChatDouble],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    # A key only in the `.env` of the working directory: the CLI reads it, the script must not.
    (tmp_path / ".env").write_text(f"GOOGLE_API_KEY={SENTINEL_KEY}\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GOOGLE_API_KEY2", SENTINEL_KEY[::-1])
    double = chat_double()
    out = tmp_path / "out"

    code = script.generate([synthetic_scenario()], out_dir=out, pause_seconds=0, llm_mode="gemini")

    assert code == 0
    captured = capsys.readouterr()
    [call] = double.calls
    assert "GOOGLE_API_KEY" not in call.kwargs["env"]  # type: ignore[operator]
    written = (out / "01-synthetic-01.md").read_text(encoding="utf-8")
    assert not leaks_secret(SENTINEL_KEY, captured.out, captured.err, written)
    assert not leaks_secret(SENTINEL_KEY[::-1], captured.out, captured.err, written)


def test_generate_writes_the_example_and_reports_it(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    chat_double()
    out = tmp_path / "new" / "folder"

    code = script.generate([synthetic_scenario()], out_dir=out, pause_seconds=0, llm_mode="gemini")

    assert code == 0
    written = out / "01-synthetic-01.md"
    assert capsys.readouterr().out.strip() == (
        f"Example 01 written: {written} (session {SESSION_ID})"
    )
    assert f"- **Session ID:** `{SESSION_ID}`" in written.read_bytes().decode("utf-8")
    assert b"\r" not in written.read_bytes()


def test_generate_replaces_an_existing_example(
    chat_double: Callable[..., ChatDouble], tmp_path: Path
) -> None:
    chat_double()
    out = tmp_path / "out"
    out.mkdir()
    (out / "01-synthetic-01.md").write_text("old content", encoding="utf-8")

    script.generate([synthetic_scenario()], out_dir=out, pause_seconds=0, llm_mode="gemini")

    assert "old content" not in (out / "01-synthetic-01.md").read_text(encoding="utf-8")


def test_pause_comes_between_scenarios_and_not_after_the_last(
    chat_double: Callable[..., ChatDouble],
    sleeps: list[float],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    chat_double()
    scenarios = [synthetic_scenario(f"0{n}") for n in (1, 2, 3)]

    code = script.generate(scenarios, out_dir=tmp_path, pause_seconds=7, llm_mode="gemini")

    assert code == 0
    assert sleeps == [7, 7]
    assert capsys.readouterr().out.count("Waiting 7 s before the next scenario.") == 2


def test_pause_zero_does_not_wait(
    chat_double: Callable[..., ChatDouble],
    sleeps: list[float],
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
) -> None:
    chat_double()

    script.generate(
        [synthetic_scenario("01"), synthetic_scenario("02")],
        out_dir=tmp_path,
        pause_seconds=0,
        llm_mode="gemini",
    )

    assert sleeps == []
    assert "Waiting" not in capsys.readouterr().out


def test_chat_failure_forwards_stderr_and_writes_nothing(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    chat_double(exit_codes=[1], stderr=b"Faltou definir a chave.\n")
    out = tmp_path / "out"

    code = script.generate(
        [synthetic_scenario("02")], out_dir=out, pause_seconds=0, llm_mode="gemini"
    )

    assert code == 1
    err = capsys.readouterr().err
    assert err.splitlines() == [
        "Faltou definir a chave.",
        "Example 02 failed: the chat exited with code 1. Nothing was written. "
        "Rerun: uv run python scripts/generate_examples.py 02",
    ]
    assert not out.exists()


def test_failure_stops_the_run_after_the_scenarios_already_written(
    chat_double: Callable[..., ChatDouble], sleeps: list[float], tmp_path: Path
) -> None:
    double = chat_double(exit_codes=[0, 1, 0])
    out = tmp_path / "out"
    scenarios = [synthetic_scenario(f"0{n}") for n in (1, 2, 3)]

    code = script.generate(scenarios, out_dir=out, pause_seconds=5, llm_mode="gemini")

    assert code == 1
    assert [path.name for path in out.iterdir()] == ["01-synthetic-01.md"]
    assert len(double.calls) == 2
    assert sleeps == [5]


def test_instability_in_the_chat_is_not_written(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    chat_double(reply=INSTABILITY_TEXT)
    out = tmp_path / "out"

    code = script.generate([synthetic_scenario()], out_dir=out, pause_seconds=0, llm_mode="gemini")

    assert code == 1
    assert capsys.readouterr().err.strip() == (
        "Example 01 failed: Morgana answered with the instability message (the model did not "
        "answer in time). Nothing was written. "
        "Rerun: uv run python scripts/generate_examples.py 01"
    )
    assert not out.exists()


def test_unwritable_output_folder_fails_closed(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    chat_double()
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("a file where the folder should be", encoding="utf-8")

    code = script.generate(
        [synthetic_scenario()], out_dir=blocker, pause_seconds=0, llm_mode="gemini"
    )

    assert code == 1
    assert f"Example 01 failed: could not write {blocker / '01-synthetic-01.md'}." in (
        capsys.readouterr().err
    )


def test_keyboard_interrupt_ends_without_a_traceback(
    chat_double: Callable[..., ChatDouble], capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    chat_double(interrupt=True)
    out = tmp_path / "out"

    code = script.main(["01", "--out", str(out), "--pause", "0"], scenarios=[synthetic_scenario()])

    assert code == 1
    assert "Traceback" not in capsys.readouterr().err
    assert not out.exists()


@dataclass(frozen=True)
class FakeRun:
    result: CliResult
    out: Path
    history: Path


@pytest.fixture(scope="module")
def fake_run(tmp_path_factory: pytest.TempPathFactory) -> FakeRun:
    """Scenarios 01 and 03 through the real script and the real CLI, once for the module."""
    root = tmp_path_factory.mktemp("generate_examples")
    shutil.copytree(DATA_DIR, root / "data")
    history = root / "history"
    history.mkdir()
    out = root / "out"
    result = run_cli(
        root,
        command=[
            sys.executable,
            str(SCRIPT),
            "01",
            "03",
            "--out",
            str(out),
            "--pause",
            "0",
            "--llm-mode",
            "fake",
        ],
        DATA_DIR=str(root / "data"),
        HISTORY_DIR=str(history),
    )
    return FakeRun(result, out, history)


def stored_texts(history: Path, session_id: str) -> list[str]:
    stored = json.loads((history / "sessions" / f"{session_id}.json").read_text(encoding="utf-8"))
    return [message["text"] for message in stored["messages"]]


def test_generates_scenario_01_end_to_end_in_fake_mode(fake_run: FakeRun) -> None:
    assert fake_run.result.returncode == 0, fake_run.result.stderr
    assert sorted(path.name for path in fake_run.out.iterdir()) == [
        "01-catalog-guitars-up-to-1000.md",
        "03-regret-order-phone-check.md",
    ]
    assert "Example 01 written:" in fake_run.result.stdout
    text = (fake_run.out / "01-catalog-guitars-up-to-1000.md").read_bytes().decode("utf-8")
    lines = text.splitlines()
    assert lines[0] == "# Example 01: Catalog: acoustic guitars up to R$ 1.000"
    assert lines[2].startswith("> **Fictitious data.**")
    assert [line.split(":**")[0] for line in lines[4:9]] == [
        "- **Scenario",
        "- **Reference date (`REFERENCE_DATE`)",
        "- **Session ID",
        "- **Non-trivial",
        "- **How it was generated",
    ]
    assert lines[5].endswith("`2026-11-07T10:00` (Saturday, 10:00, America/Campo_Grande)")
    assert lines[7] == "- **Non-trivial:** No"
    assert "`LLM_MODE=fake`" in lines[8]
    assert text.rstrip("\n").splitlines()[-2] == ""
    assert text.split("\n## What it demonstrates\n\n")[1].strip() != ""
    assert text.rstrip().endswith(script.SCENARIOS[0].note)


def test_generated_example_has_the_cli_transcript_and_matches_the_history(
    fake_run: FakeRun,
) -> None:
    text = (fake_run.out / "01-catalog-guitars-up-to-1000.md").read_bytes().decode("utf-8")
    [session_id] = re.findall(rf"^- \*\*Session ID:\*\* `({SESSION_ID_PATTERN})`$", text, re.M)

    assert re.findall(r"^## Sessão (\S+)$", text, re.M) == [session_id]
    assert "# Conversa com a Morgana\n" in text
    assert "- Data de referência (REFERENCE_DATE): 07/11/2026 10:00\n" in text
    assert re.search(r"^- Gerada em: \d{2}/\d{2}/\d{4} \d{2}:\d{2}$", text, re.M)
    turns = turns_of(text)
    assert [label for label, _ in turns] == ["Cliente", "Morgana", "Cliente", "Morgana"]
    assert [body for label, body in turns if label == "Cliente"] == list(EXPECTED_SCENARIOS[0][4])
    stored = stored_texts(fake_run.history, session_id)
    assert len(stored) == 4
    assert stored == [body for _, body in turns]


def test_generated_example_masks_the_phone(fake_run: FakeRun) -> None:
    text = (fake_run.out / "03-regret-order-phone-check.md").read_bytes().decode("utf-8")

    assert "**Cliente:** Meu telefone é (67) *****-0123\n" in text
    assert "2026-02-19T10:00` (Thursday, 10:00, America/Campo_Grande)" in text
    files = [*fake_run.out.rglob("*"), *fake_run.history.rglob("*")]
    for path in (path for path in files if path.is_file()):
        assert "99789" not in path.read_bytes().decode("utf-8", errors="replace"), path.name


def test_chat_failure_writes_nothing(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    history = tmp_path / "history"
    history.mkdir()

    result = run_cli(
        tmp_path,
        command=[sys.executable, str(SCRIPT), "02", "--out", str(out), "--pause", "0"],
        HISTORY_DIR=str(history),
    )

    assert result.returncode == 1
    assert "Faltou definir GOOGLE_API_KEY no arquivo .env (veja .env.example)." in result.stderr
    assert "Example 02 failed:" in result.stderr
    assert "Rerun: uv run python scripts/generate_examples.py 02" in result.stderr
    assert list(out.iterdir()) == []
    assert "Traceback" not in result.stderr
