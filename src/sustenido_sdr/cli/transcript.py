"""The Markdown transcript of `sustenido-sdr chat --save` (PRD §6 F13).

The transcript is the raw material of the example conversations (F14): a title, one section per
session of the run (the first one and each `/novo`), and the turns as `**Cliente:**` and
`**Morgana:**` paragraphs. The whole file is rewritten after every change, through a temporary file
in the same folder and an atomic replace, so an interruption never leaves it half written and it
always matches what was shown (F13 spec §6).

Red zone adjacent (Regra 10): this module writes what it is given. The caller hands over the masked
message of the customer that the agent returns, never the typed line.
"""

from __future__ import annotations

import contextlib
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from sustenido_sdr.clock import APP_TZ, Clock
from sustenido_sdr.facts import format_date, format_time

TITLE = "# Conversa com a Morgana"
SECTION_TITLE = "## Sessão {id}"
REFERENCE_DATE_LINE = "- Data de referência (REFERENCE_DATE): {moment}"
GENERATED_LINE = "- Gerada em: {moment}"
CUSTOMER_LABEL = "**Cliente:**"
REPLY_LABEL = "**Morgana:**"


class TranscriptWriteError(Exception):
    """The transcript file could not be written; `path` is the path as the customer typed it."""

    def __init__(self, path: str) -> None:
        super().__init__(f"Could not write the transcript to {path}.")
        self.path = path


@dataclass
class _Section:
    session_id: str
    generated_at: str
    turns: list[tuple[str, str]] = field(default_factory=list)


def _format_moment(moment: datetime) -> str:
    local = moment.astimezone(APP_TZ)
    return f"{format_date(local.date())} {format_time(local.timetz())}"


class Transcript:
    """The turns of the run in memory and the file that mirrors them."""

    def __init__(self, path: str | Path, *, reference_date: datetime | None, clock: Clock) -> None:
        self._shown_path = str(path)
        self._path = Path(path)
        self._reference_line = (
            REFERENCE_DATE_LINE.format(moment=_format_moment(reference_date))
            if reference_date is not None
            else None
        )
        self._clock = clock
        self._sections: list[_Section] = []

    def start_session(self, session_id: str) -> None:
        """Open a section for the session and write the file; raises `TranscriptWriteError`."""
        generated_at = _format_moment(self._clock.now())
        self._sections.append(_Section(session_id, generated_at))
        self._write()

    def add_turn(self, customer_text: str, reply_text: str) -> None:
        """Add a turn to the current section and write the file; raises `TranscriptWriteError`.

        A turn whose write failed stays in memory, so the next write brings it to the file.
        """
        if not self._sections:
            raise ValueError("start_session must come before add_turn")
        self._sections[-1].turns.append((customer_text, reply_text))
        self._write()

    def _render(self) -> str:
        blocks = [TITLE]
        for section in self._sections:
            blocks.append(SECTION_TITLE.format(id=section.session_id))
            header = [GENERATED_LINE.format(moment=section.generated_at)]
            if self._reference_line is not None:
                header.insert(0, self._reference_line)
            blocks.append("\n".join(header))
            for customer_text, reply_text in section.turns:
                blocks.append(f"{CUSTOMER_LABEL} {customer_text}")
                blocks.append(f"{REPLY_LABEL} {reply_text}")
        return "\n\n".join(blocks) + "\n"

    def _write(self) -> None:
        content = self._render()
        temporary: Path | None = None
        try:
            descriptor, name = tempfile.mkstemp(
                dir=self._path.parent, prefix=f".{self._path.name}.", suffix=".tmp"
            )
            temporary = Path(name)
            with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            os.replace(temporary, self._path)
        except OSError as error:
            if temporary is not None:
                with contextlib.suppress(OSError):
                    temporary.unlink(missing_ok=True)
            raise TranscriptWriteError(self._shown_path) from error
