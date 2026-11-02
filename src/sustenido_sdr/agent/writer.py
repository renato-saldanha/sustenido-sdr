"""The writer of Morgana: one model call that turns the fact block into the reply (F05 spec §3, §5).

The chat model arrives built by the composition root at the writing temperature; this module only
sends the messages and reads the text. An empty draft and a failure of the provider are the same
thing for the caller, `WriterModelError`, which the call policy tries again. The error carries a
fixed message and no cause: the SDK error may hold the request (Regra 14), so the log gets only its
type and the code frames.
"""

from __future__ import annotations

import logging
import traceback
from collections.abc import Sequence

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage

from sustenido_sdr.agent.calls import ModelCallFailure
from sustenido_sdr.agent.prompt import WriterBrief, rewrite_messages, writer_messages
from sustenido_sdr.guardrails import Violation
from sustenido_sdr.logging import mask_sensitive

# Temperature of the writing, at most 0.2 (PRD §6 F05; limites-criticos.md).
WRITER_TEMPERATURE = 0.2

WRITER_FAILURE_MESSAGE = "The writer model call failed."

logger = logging.getLogger(__name__)


class WriterModelError(ModelCallFailure):
    """The provider failed or the draft came back empty. The message is fixed."""

    def __init__(self) -> None:
        super().__init__(WRITER_FAILURE_MESSAGE)


def _text_of(content: str | list[str | dict[str, object]]) -> str | None:
    """The text of a model reply, which some models send as a list of content blocks.

    `None` for a block shape we do not know, which counts as a failed call.
    """
    if isinstance(content, str):
        return content
    parts = []
    for block in content:
        if isinstance(block, str):
            parts.append(block)
        elif not isinstance(block, dict):
            return None
        elif isinstance(block.get("text"), str):
            parts.append(str(block["text"]))
    return "".join(parts)


class MorganaWriter:
    """Drafts and redrafts the reply of Morgana over an injected chat model."""

    def __init__(self, chat_model: BaseChatModel) -> None:
        self._chat_model = chat_model

    @property
    def chat_model(self) -> BaseChatModel:
        return self._chat_model

    def __repr__(self) -> str:
        # The model's own repr is not part of ours: nothing about its configuration is printed.
        return f"MorganaWriter(chat_model={type(self._chat_model).__name__})"

    def draft(self, brief: WriterBrief) -> str:
        """The first draft. Raises `WriterModelError` on a provider failure or an empty draft."""
        return self._ask(writer_messages(brief))

    def redraft(self, brief: WriterBrief, previous: str, violations: Sequence[Violation]) -> str:
        """The draft rewritten once, after the guard rejected `previous` for `violations`."""
        return self._ask(rewrite_messages(brief, previous, violations))

    def _ask(self, messages: list[BaseMessage]) -> str:
        failed = False
        text: str | None = None
        try:
            response = self._chat_model.invoke(messages)
            text = _text_of(response.content)
        except Exception as error:  # noqa: BLE001 - provider boundary: fail closed, no detail
            failed = True
            # The SDK error can carry the request (phone, key): log its type and the code frames
            # only, never its text (Regra 14).
            logger.warning(
                "Writer model call failed (%s)\n%s",
                type(error).__name__,
                mask_sensitive("".join(traceback.format_tb(error.__traceback__))),
            )
        # Raised outside the `except`, so the provider error is neither cause nor context.
        if failed:
            raise WriterModelError
        if text is None or not text.strip():
            logger.warning("Writer returned an empty or unreadable draft")
            raise WriterModelError
        return text.strip()
