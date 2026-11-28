"""Injectable chat and embedding providers (PRD §6 F01).

`LLM_MODE=gemini` builds the LangChain Gemini classes; `LLM_MODE=fake` builds deterministic
doubles, so the whole application runs without a key and without network. Building never
touches the network; `validate_gemini_key` is the one light authenticated call, made by the
startup check.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from langchain_core.embeddings import DeterministicFakeEmbedding, Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field, SecretStr

from sustenido_sdr.config import LLMMode

if TYPE_CHECKING:
    from langchain_core.callbacks import CallbackManagerForLLMRun

    from sustenido_sdr.config import Settings

FAKE_EMBEDDING_DIMENSION = 64
FAKE_DEFAULT_RESPONSE = "Resposta de teste do modo fake."

MILLISECONDS_PER_SECOND = 1000
MIN_TIMEOUT_MS = 1
# The key check's whole budget in startup.py: the 10 s start-up limit is wall clock (F01 spec §5).
# The SDK import (~1.6-1.9 s, more on a cold machine) comes out of the same budget, so the call
# itself gets ~6.5 s.
GEMINI_KEY_CHECK_TIMEOUT_SECONDS = 8.0
_KEY_REJECTED_STATUSES = frozenset({401, 403})
_BAD_REQUEST_STATUS = 400
_KEY_REASON_PREFIX = "API_KEY"
_MODEL_NOT_FOUND_STATUS = 404


class GeminiKeyCheckError(Exception):
    """The key check did not succeed. Messages never include the key or a response body."""


class GeminiKeyRejectedError(GeminiKeyCheckError):
    """Gemini refused the key."""


class GeminiModelNotFoundError(GeminiKeyCheckError):
    """The key works, but the configured chat model does not exist."""


class GeminiUnavailableError(GeminiKeyCheckError):
    """No network, timeout or server trouble: the key could not be checked."""


class FakeChatModel(BaseChatModel):
    """Scripted, deterministic chat double that records every request it receives.

    Replies come from `responses` in order; once they run out, `default_response`.
    """

    responses: list[str] = Field(default_factory=list)
    default_response: str = FAKE_DEFAULT_RESPONSE
    requests: list[list[BaseMessage]] = Field(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "sustenido-fake-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,  # LangChain passes provider-specific options through untyped kwargs
    ) -> ChatResult:
        self.requests.append(list(messages))
        content = self.responses.pop(0) if self.responses else self.default_response
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])


def _require_key(settings: Settings) -> SecretStr:
    if settings.google_api_key is None:
        raise ValueError("gemini mode needs GOOGLE_API_KEY (Settings validates this)")
    return settings.google_api_key


def build_chat_model(settings: Settings, temperature: float) -> BaseChatModel:
    """The chat model of the configured mode. No network call happens here."""
    if settings.llm_mode is LLMMode.FAKE:
        return FakeChatModel()
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(
        model=settings.chat_model,
        google_api_key=_require_key(settings),
        temperature=temperature,
    )


def build_embeddings(settings: Settings) -> Embeddings:
    """The embeddings of the configured mode, behind the file cache when `EMBEDDINGS_CACHE_FILE`
    is set. No network call happens here."""
    embeddings, model = _mode_embeddings(settings)
    if settings.embeddings_cache_file is None:
        return embeddings
    from sustenido_sdr.embedding_cache import CachedEmbeddings

    # The cache gets the provider object and the model name, never the key (Regra 14).
    return CachedEmbeddings(embeddings, settings.embeddings_cache_file, model=model)


def _mode_embeddings(settings: Settings) -> tuple[Embeddings, str]:
    """The provider's embeddings and the model name that keys their cached vectors."""
    if settings.llm_mode is LLMMode.FAKE:
        # Hash-seeded vectors: reproducible, with no semantic meaning.
        fake = DeterministicFakeEmbedding(size=FAKE_EMBEDDING_DIMENSION)
        return fake, f"fake-{FAKE_EMBEDDING_DIMENSION}"
    from langchain_google_genai import GoogleGenerativeAIEmbeddings

    gemini = GoogleGenerativeAIEmbeddings(
        model=settings.embedding_model,
        google_api_key=_require_key(settings),
    )
    return gemini, settings.embedding_model


def validate_gemini_key(
    settings: Settings,
    timeout: float = GEMINI_KEY_CHECK_TIMEOUT_SECONDS,
    *,
    base_url: str | None = None,
) -> None:
    """Fetch the configured chat model's metadata through the SDK client; raise if that fails.

    The authenticated request is built and sent by the Gemini SDK that LangChain wraps: no code
    of ours reads the key's value or assembles a request, a URL or a header with it (Regra 14).
    `base_url` points the client at a stand-in server in tests; `None` is the real endpoint.
    """
    # The SDK reads a timeout of 0 as "no limit": with no time left, refuse to run the check.
    if timeout <= 0:
        raise GeminiUnavailableError("No time left for the Gemini key check")
    from langchain_google_genai import ChatGoogleGenerativeAI

    chat = ChatGoogleGenerativeAI(
        model=settings.chat_model,
        google_api_key=_require_key(settings),
        base_url=base_url,
    )
    # The SDK's errors can carry the response body, so only the status code and the error type
    # leave this function. The failure is raised below, outside the `except`, so the original
    # exception stays reachable neither as cause nor as context (Regra 14).
    failure: GeminiKeyCheckError | None = None
    try:
        # The SDK takes the timeout per call, in milliseconds; the model's own `timeout` field
        # only covers `generate`.
        chat.client.models.get(  # type: ignore[union-attr]
            model=settings.chat_model,
            config={"http_options": {"timeout": _timeout_ms(timeout)}},
        )
    except Exception as error:  # noqa: BLE001 - third-party boundary: fail closed, no detail
        failure = _key_check_failure(error)
    if failure is not None:
        raise failure


def _timeout_ms(seconds: float) -> int:
    # Under 1 ms the cast gives 0, and the SDK reads 0 as "no limit".
    return max(MIN_TIMEOUT_MS, int(seconds * MILLISECONDS_PER_SECOND))


def _error_reasons(error: Exception) -> set[str]:
    """The ErrorInfo `reason` codes of a Gemini error (structured data, never the message)."""
    details = getattr(error, "details", None)
    inner = details.get("error", details) if isinstance(details, dict) else None
    items = inner.get("details") if isinstance(inner, dict) else None
    return {
        item["reason"]
        for item in items or []
        if isinstance(item, dict) and isinstance(item.get("reason"), str)
    }


def _key_check_failure(error: Exception) -> GeminiKeyCheckError:
    """Classify an SDK error by its HTTP status, reason code or type only, never by its text."""
    status = getattr(error, "code", None)
    if status in _KEY_REJECTED_STATUSES:
        return GeminiKeyRejectedError(f"Gemini refused the key (HTTP {status})")
    if status == _BAD_REQUEST_STATUS:
        # Gemini answers 400 both for a bad key (reason API_KEY_INVALID) and for a bad argument,
        # such as a malformed model name; telling the user to change a good key would mislead.
        if any(reason.startswith(_KEY_REASON_PREFIX) for reason in _error_reasons(error)):
            return GeminiKeyRejectedError("Gemini refused the key (HTTP 400)")
        return GeminiModelNotFoundError("Gemini rejected the chat model name (HTTP 400)")
    if status == _MODEL_NOT_FOUND_STATUS:
        return GeminiModelNotFoundError("Gemini chat model not found (HTTP 404)")
    if isinstance(status, int):
        return GeminiUnavailableError(f"Gemini key check got HTTP {status}")
    return GeminiUnavailableError(f"Gemini unreachable ({type(error).__name__})")
