"""`sustenido-sdr chat --save`: the Markdown transcript of the conversation (CLI-SAVE-* of F13).

Red zone adjacent (Regra 10): the transcript holds the masked message that the agent returns, never
the line the customer typed, so a phone number never reaches the disk through this file.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from sustenido_sdr.cli.transcript import Transcript, TranscriptWriteError
from sustenido_sdr.clock import APP_TZ, FixedClock
from tests.unit.agent.conftest import OWNER_PHONE, OWNER_PHONE_MARKER
from tests.unit.chat_support import (
    ChatRunner,
    ScriptedStdin,
    seed_session,
    session_lines,
    stored_texts,
)

REFERENCE = "2026-11-07T10:00"
REFERENCE_LINE = "- Data de referência (REFERENCE_DATE): 07/11/2026 10:00"
GENERATED_PATTERN = re.compile(r"^- Gerada em: (\d{2}/\d{2}/\d{4} \d{2}:\d{2})$", re.MULTILINE)
GD20_SENTENCE = "O Takamine GD20 Dreadnought Natural sai por R$ 2.199,00."
GD20_QUESTION = "quanto custa o Takamine GD20?"
WRITE_MESSAGE = "Não consegui gravar a transcrição em {path}."


@pytest.fixture
def transcript_path(tmp_path: Path) -> Path:
    folder = tmp_path / "transcripts"
    folder.mkdir()
    return folder / "conversa.md"


def read(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def test_transcript_header_and_turns(chat: ChatRunner, transcript_path: Path) -> None:
    chat.harness.route(["chat"], 0.95)
    chat.harness.route(["product"], 0.9, product="Takamine GD20")
    chat.harness.draft(GD20_SENTENCE)

    result = chat.run(
        "--save",
        str(transcript_path),
        lines=["oi", GD20_QUESTION, "/sair"],
        REFERENCE_DATE=REFERENCE,
    )

    assert result.code == 0
    [match] = session_lines(result.stdout)
    text = read(transcript_path)
    assert text.startswith("# Conversa com a Morgana\n")
    assert text.count("# Conversa com a Morgana") == 1
    assert f"## Sessão {match['id']}\n" in text
    assert REFERENCE_LINE in text.splitlines()
    assert GENERATED_PATTERN.search(text)
    # Each turn is the text of the message recorded in the history of the session, in order.
    first_question, first_reply, second_question, second_reply = stored_texts(chat, match["id"])
    positions = [
        text.index(f"**Cliente:** {first_question}\n"),
        text.index(f"**Morgana:** {first_reply}\n"),
        text.index(f"**Cliente:** {second_question}\n"),
        text.index(f"**Morgana:** {second_reply}\n"),
    ]
    assert positions == sorted(positions)
    assert GD20_SENTENCE in second_reply
    assert text.endswith(f"**Morgana:** {second_reply}\n")


def test_transcript_without_reference_date(chat: ChatRunner, transcript_path: Path) -> None:
    chat.harness.route(["chat"], 0.95)

    result = chat.run("--save", str(transcript_path), lines=["oi", "/sair"])

    assert result.code == 0
    [match] = session_lines(result.stdout)
    text = read(transcript_path)
    assert f"## Sessão {match['id']}" in text
    assert "Data de referência" not in text
    assert "**Cliente:** oi" in text.splitlines()


def test_the_generation_date_is_the_system_clock_not_the_reference_date(
    chat: ChatRunner, transcript_path: Path
) -> None:
    chat.run("--save", str(transcript_path), lines=["/sair"], REFERENCE_DATE=REFERENCE)

    [generated] = GENERATED_PATTERN.findall(read(transcript_path))
    moment = datetime.strptime(generated, "%d/%m/%Y %H:%M").replace(tzinfo=APP_TZ)
    assert abs(datetime.now(APP_TZ) - moment) <= timedelta(minutes=2)


def test_transcript_is_rewritten_after_each_turn(chat: ChatRunner, transcript_path: Path) -> None:
    chat.harness.route(["chat"], 0.95)
    chat.harness.route(["chat"], 0.95)
    seen: dict[str, str] = {}
    stdin = ScriptedStdin(
        ["oi", "oi de novo", "/sair"],
        before_read={1: lambda: seen.update(second_read=read(transcript_path))},
    )

    result = chat.run("--save", str(transcript_path), stdin=stdin)

    assert result.code == 0
    [match] = session_lines(result.stdout)
    first_question, first_reply, _, _ = stored_texts(chat, match["id"])
    assert f"**Cliente:** {first_question}\n" in seen["second_read"]
    assert f"**Morgana:** {first_reply}\n" in seen["second_read"]
    assert "oi de novo" not in seen["second_read"]
    assert "**Cliente:** oi de novo" in read(transcript_path)


def test_the_header_is_written_when_the_chat_opens(chat: ChatRunner, transcript_path: Path) -> None:
    seen: dict[str, str] = {}
    stdin = ScriptedStdin(
        ["/sair"], before_read={0: lambda: seen.update(first_read=read(transcript_path))}
    )

    result = chat.run("--save", str(transcript_path), stdin=stdin)

    [match] = session_lines(result.stdout)
    assert f"## Sessão {match['id']}" in seen["first_read"]
    assert "**Cliente:**" not in seen["first_read"]


def test_new_command_opens_a_new_section_in_the_same_file(
    chat: ChatRunner, transcript_path: Path
) -> None:
    chat.harness.route(["chat"], 0.95)
    chat.harness.route(["chat"], 0.95)

    result = chat.run("--save", str(transcript_path), lines=["oi", "/novo", "oi", "/sair"])

    first, second = session_lines(result.stdout)
    text = read(transcript_path)
    assert text.count("# Conversa com a Morgana") == 1
    assert text.index(f"## Sessão {first['id']}") < text.index(f"## Sessão {second['id']}")
    assert len(GENERATED_PATTERN.findall(text)) == 2
    first_section, second_section = text.split(f"## Sessão {second['id']}")
    assert first_section.count("**Cliente:** oi") == 1
    assert second_section.count("**Cliente:** oi") == 1


def test_a_resumed_session_is_saved_under_its_own_id(
    chat: ChatRunner, transcript_path: Path
) -> None:
    session_id = seed_session(chat.harness)
    chat.harness.route(["chat"], 0.95)

    chat.run("--session", session_id, "--save", str(transcript_path), lines=["oi", "/sair"])

    text = read(transcript_path)
    assert f"## Sessão {session_id}" in text
    # Only what was said in this run: the earlier turn stays in the history, not in the file.
    assert GD20_QUESTION not in text


def test_an_existing_file_is_replaced_when_the_chat_opens(
    chat: ChatRunner, transcript_path: Path
) -> None:
    transcript_path.write_text("conversa de ontem\n", encoding="utf-8")

    chat.run("--save", str(transcript_path), lines=["/sair"])

    assert "conversa de ontem" not in read(transcript_path)


def test_transcript_masks_the_phone(chat: ChatRunner, transcript_path: Path) -> None:
    chat.harness.route(["order"], 0.9)
    chat.harness.draft("Obrigada, Ana! O pedido 8 tem total de R$ 349,90.")

    result = chat.run(
        "--save", str(transcript_path), lines=[f"pedido 8, meu telefone é {OWNER_PHONE}", "/sair"]
    )

    assert result.code == 0
    text = read(transcript_path)
    assert "pedido 8, meu telefone é (67) *****-7821" in text
    assert OWNER_PHONE not in text
    leaking = [
        path.name
        for folder in (transcript_path.parent, chat.harness.history_dir)
        for path in folder.rglob("*")
        if path.is_file() and OWNER_PHONE_MARKER.encode() in path.read_bytes()
    ]
    assert leaking == []


def test_transcript_unwritable_path_exits_1(chat: ChatRunner, tmp_path: Path) -> None:
    path = str(tmp_path / "nao-existe" / "conversa.md")

    result = chat.run("--save", path, lines=["/sair"])

    assert result.code == 1
    assert WRITE_MESSAGE.format(path=path) in result.stderr
    assert "Você: " not in result.stdout


def test_a_write_failure_during_the_conversation_does_not_stop_the_chat(
    chat: ChatRunner, transcript_path: Path
) -> None:
    for _ in range(3):
        chat.harness.route(["chat"], 0.95)

    def block_the_file() -> None:
        # A directory where the file was: the replacement of the file fails on any system.
        transcript_path.unlink()
        transcript_path.mkdir()

    def release_the_file() -> None:
        transcript_path.rmdir()

    stdin = ScriptedStdin(
        ["oi", "oi de novo", "e de novo", "/sair"],
        before_read={1: block_the_file, 2: release_the_file},
    )

    result = chat.run("--save", str(transcript_path), stdin=stdin)

    assert result.code == 0
    assert result.stderr.count(WRITE_MESSAGE.format(path=transcript_path)) == 1
    assert result.stdout.splitlines()[-1] == "Até mais! 🎶"
    # The turn that failed to be written is in the file with the next one.
    text = read(transcript_path)
    assert text.count("**Cliente:** oi\n") == 1
    assert "**Cliente:** oi de novo\n" in text
    assert "**Cliente:** e de novo\n" in text
    assert [path.name for path in transcript_path.parent.iterdir()] == ["conversa.md"]


# -- the Transcript on its own -----------------------------------------------------------------


def make_transcript(path: Path, *, reference: str | None = REFERENCE) -> Transcript:
    from sustenido_sdr.config import parse_reference_date

    return Transcript(
        path,
        reference_date=parse_reference_date(reference) if reference else None,
        clock=FixedClock(datetime(2026, 11, 2, 18, 40, tzinfo=APP_TZ)),
    )


def test_the_file_has_the_documented_format(transcript_path: Path) -> None:
    transcript = make_transcript(transcript_path)
    transcript.start_session("k3f9a2x7qm")
    transcript.add_turn(GD20_QUESTION, f"{GD20_SENTENCE}\n\nQuer ver as formas de pagamento?")

    assert read(transcript_path) == (
        "# Conversa com a Morgana\n\n"
        "## Sessão k3f9a2x7qm\n\n"
        "- Data de referência (REFERENCE_DATE): 07/11/2026 10:00\n"
        "- Gerada em: 02/11/2026 18:40\n\n"
        f"**Cliente:** {GD20_QUESTION}\n\n"
        f"**Morgana:** {GD20_SENTENCE}\n\nQuer ver as formas de pagamento?\n"
    )


def test_the_file_uses_unix_line_breaks_and_utf8(transcript_path: Path) -> None:
    transcript = make_transcript(transcript_path, reference=None)
    transcript.start_session("k3f9a2x7qm")
    transcript.add_turn("olá", "Oi! Empório 🎶")

    raw = transcript_path.read_bytes()
    assert b"\r" not in raw
    assert "Empório 🎶".encode() in raw


def test_a_turn_before_any_session_is_a_programming_error(transcript_path: Path) -> None:
    transcript = make_transcript(transcript_path)

    with pytest.raises(ValueError):
        transcript.add_turn("oi", "oi")


def test_a_directory_as_target_is_a_write_error(tmp_path: Path) -> None:
    transcript = make_transcript(tmp_path)

    with pytest.raises(TranscriptWriteError) as raised:
        transcript.start_session("k3f9a2x7qm")

    assert raised.value.path == str(tmp_path)
