"""Injectable providers: fake doubles, Gemini construction and the key check (SVC-PROVIDERS-*)."""

from __future__ import annotations

import socket
import threading
import urllib.request
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import HumanMessage
from langsmith.utils import tracing_is_enabled

from sustenido_sdr.config import load_settings
from sustenido_sdr.providers import (
    FakeChatModel,
    GeminiKeyCheckError,
    GeminiKeyRejectedError,
    GeminiModelNotFoundError,
    GeminiUnavailableError,
    build_chat_model,
    build_embeddings,
    validate_gemini_key,
)
from tests.conftest import leaks_secret

FAKE_DIMENSION = 64


def _settings(monkeypatch: pytest.MonkeyPatch, **env: str):
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    return load_settings(env_file=None)


def test_fake_chat_is_deterministic(
    monkeypatch: pytest.MonkeyPatch, network_attempts: list[tuple[object, ...]]
) -> None:
    chat = build_chat_model(_settings(monkeypatch, LLM_MODE="fake"), temperature=0)
    messages = [HumanMessage("quanto custa o violão?")]
    assert isinstance(chat, FakeChatModel)
    assert chat.invoke(messages).content == chat.invoke(messages).content
    assert network_attempts == []


def test_fake_chat_records_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    chat = build_chat_model(_settings(monkeypatch, LLM_MODE="fake"), temperature=0)
    chat.invoke("oi")
    chat.invoke("quanto custa?")
    assert [request[-1].content for request in chat.requests] == ["oi", "quanto custa?"]


def test_fake_chat_follows_script_then_default() -> None:
    chat = FakeChatModel(responses=["primeira", "segunda"], default_response="padrão")
    replies = [chat.invoke("x").content for _ in range(3)]
    assert replies == ["primeira", "segunda", "padrão"]


def test_fake_embeddings_deterministic_and_fixed_size(
    monkeypatch: pytest.MonkeyPatch, network_attempts: list[tuple[object, ...]]
) -> None:
    settings = _settings(monkeypatch, LLM_MODE="fake")
    embeddings = build_embeddings(settings)
    first, again, other = (embeddings.embed_query(t) for t in ("violão", "violão", "guitarra"))
    assert first == again
    assert first != other
    assert {len(first), len(again), len(other)} == {FAKE_DIMENSION}
    assert build_embeddings(settings).embed_documents(["violão"]) == [first]
    assert network_attempts == []


def test_fake_mode_makes_no_network_call(
    monkeypatch: pytest.MonkeyPatch, network_attempts: list[tuple[object, ...]]
) -> None:
    settings = _settings(monkeypatch, LLM_MODE="fake")
    build_chat_model(settings, temperature=0.2).invoke("oi")
    build_embeddings(settings).embed_documents(["violão", "bateria"])
    assert network_attempts == []


def test_gemini_mode_builds_with_configured_models(
    monkeypatch: pytest.MonkeyPatch,
    network_attempts: list[tuple[object, ...]],
    sentinel_key: str,
) -> None:
    from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

    settings = _settings(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    chat = build_chat_model(settings, temperature=0.2)
    embeddings = build_embeddings(settings)
    assert isinstance(chat, ChatGoogleGenerativeAI)
    assert chat.model == "gemini-3.5-flash-lite"
    assert chat.temperature == pytest.approx(0.2)
    assert isinstance(embeddings, GoogleGenerativeAIEmbeddings)
    assert embeddings.model == "gemini-embedding-001"
    assert network_attempts == []
    assert not leaks_secret(sentinel_key, repr(chat), repr(embeddings))


def test_gemini_mode_uses_models_from_configuration(
    monkeypatch: pytest.MonkeyPatch, sentinel_key: str
) -> None:
    settings = _settings(
        monkeypatch,
        LLM_MODE="gemini",
        GOOGLE_API_KEY=sentinel_key,
        GEMINI_CHAT_MODEL="gemini-2.5-pro",
        GEMINI_EMBEDDING_MODEL="text-embedding-004",
    )
    assert build_chat_model(settings, temperature=0).model == "gemini-2.5-pro"
    assert build_embeddings(settings).model == "text-embedding-004"


# --- Key check against a local stand-in for the Gemini API (the network boundary). ---


class _GeminiStub(BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - http.server naming
        server = self.server
        server.seen.append((self.path, self.headers.get("x-goog-api-key")))  # type: ignore[attr-defined]
        body = server.body  # type: ignore[attr-defined]
        self.send_response(server.status)  # type: ignore[attr-defined]
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


@pytest.fixture
def gemini_stub() -> Iterator[ThreadingHTTPServer]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _GeminiStub)
    server.status = 200  # type: ignore[attr-defined]
    server.body = b'{"error": {"message": "stub"}}'  # type: ignore[attr-defined]
    server.seen = []  # type: ignore[attr-defined]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def _stub_url(server: ThreadingHTTPServer) -> str:
    host, port = server.server_address[:2]
    return f"http://{host}:{port}"


def _gemini_settings(monkeypatch: pytest.MonkeyPatch, key: str):
    return _settings(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=key)


def test_key_check_goes_through_the_sdk_not_hand_written_http(
    monkeypatch: pytest.MonkeyPatch, gemini_stub: ThreadingHTTPServer, sentinel_key: str
) -> None:
    """Regras 14, 28: no code of ours builds a request or touches the key's value."""

    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("the key check must not build its own HTTP request")

    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    settings = _gemini_settings(monkeypatch, sentinel_key)
    validate_gemini_key(settings, timeout=2, base_url=_stub_url(gemini_stub))
    ((path, _),) = gemini_stub.seen  # type: ignore[attr-defined]
    assert path == "/v1beta/models/gemini-3.5-flash-lite"
    assert sentinel_key not in path


# What Gemini sends for a bad key: HTTP 400 with the ErrorInfo reason API_KEY_INVALID.
_BAD_KEY_BODY = (
    b'{"error": {"code": 400, "message": "API key not valid.", "status": "INVALID_ARGUMENT",'
    b' "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",'
    b' "reason": "API_KEY_INVALID", "domain": "googleapis.com"}]}}'
)
# HTTP 400 for something else, such as a malformed model name: no ErrorInfo reason.
_BAD_ARGUMENT_BODY = (
    b'{"error": {"code": 400, "message": "bad model", "status": "INVALID_ARGUMENT"}}'
)


def test_key_check_bad_key_is_rejected(
    monkeypatch: pytest.MonkeyPatch, gemini_stub: ThreadingHTTPServer, sentinel_key: str
) -> None:
    gemini_stub.status = 400  # type: ignore[attr-defined]
    gemini_stub.body = _BAD_KEY_BODY  # type: ignore[attr-defined]
    with pytest.raises(GeminiKeyRejectedError):
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=2,
            base_url=_stub_url(gemini_stub),
        )


def test_key_check_bad_argument_is_not_a_rejected_key(
    monkeypatch: pytest.MonkeyPatch, gemini_stub: ThreadingHTTPServer, sentinel_key: str
) -> None:
    """A valid key with a malformed model name must not tell the user to change the key."""
    gemini_stub.status = 400  # type: ignore[attr-defined]
    gemini_stub.body = _BAD_ARGUMENT_BODY  # type: ignore[attr-defined]
    with pytest.raises(GeminiModelNotFoundError):
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=2,
            base_url=_stub_url(gemini_stub),
        )


@pytest.mark.parametrize("status", [401, 403])
def test_key_check_rejected(
    monkeypatch: pytest.MonkeyPatch,
    gemini_stub: ThreadingHTTPServer,
    sentinel_key: str,
    status: int,
) -> None:
    gemini_stub.status = status  # type: ignore[attr-defined]
    with pytest.raises(GeminiKeyRejectedError) as info:
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=2,
            base_url=_stub_url(gemini_stub),
        )
    assert not leaks_secret(sentinel_key, str(info.value), repr(info.value))


def test_key_check_unknown_model(
    monkeypatch: pytest.MonkeyPatch, gemini_stub: ThreadingHTTPServer, sentinel_key: str
) -> None:
    gemini_stub.status = 404  # type: ignore[attr-defined]
    with pytest.raises(GeminiModelNotFoundError):
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=2,
            base_url=_stub_url(gemini_stub),
        )


@pytest.mark.parametrize("status", [429, 500, 503])
def test_key_check_server_trouble_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    gemini_stub: ThreadingHTTPServer,
    sentinel_key: str,
    status: int,
) -> None:
    gemini_stub.status = status  # type: ignore[attr-defined]
    with pytest.raises(GeminiUnavailableError):
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=2,
            base_url=_stub_url(gemini_stub),
        )


@pytest.mark.parametrize("status", [400, 404, 500])
def test_key_check_errors_carry_no_original_exception(
    monkeypatch: pytest.MonkeyPatch,
    gemini_stub: ThreadingHTTPServer,
    sentinel_key: str,
    status: int,
) -> None:
    """Regra 14: the SDK's exception can hold the request and response, so it must not travel."""
    gemini_stub.status = status  # type: ignore[attr-defined]
    with pytest.raises(GeminiKeyCheckError) as info:
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=2,
            base_url=_stub_url(gemini_stub),
        )
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


@pytest.mark.parametrize("timeout", [0, 0.0, -1.0])
def test_key_check_without_time_left_fails_without_calling_gemini(
    monkeypatch: pytest.MonkeyPatch,
    gemini_stub: ThreadingHTTPServer,
    sentinel_key: str,
    timeout: float,
) -> None:
    """A zero timeout means "no limit" to the SDK: the check must refuse to run instead."""
    with pytest.raises(GeminiUnavailableError):
        validate_gemini_key(
            _gemini_settings(monkeypatch, sentinel_key),
            timeout=timeout,
            base_url=_stub_url(gemini_stub),
        )
    assert gemini_stub.seen == []  # type: ignore[attr-defined]


@pytest.mark.parametrize(("timeout", "expected_ms"), [(2, 2000), (0.0005, 1)])
def test_key_check_never_hands_the_sdk_a_zero_timeout(
    monkeypatch: pytest.MonkeyPatch, sentinel_key: str, timeout: float, expected_ms: int
) -> None:
    """A timeout under 1 ms rounds to 0 ms, which the SDK reads as "no limit"."""
    from google.genai.models import Models

    seen: list[object] = []

    def record(self: object, *args: object, **kwargs: object) -> None:
        seen.append(kwargs["config"])
        raise OSError("stop here: only the timeout handed to the SDK matters")

    monkeypatch.setattr(Models, "get", record)
    with pytest.raises(GeminiUnavailableError):
        validate_gemini_key(_gemini_settings(monkeypatch, sentinel_key), timeout=timeout)
    assert seen == [{"http_options": {"timeout": expected_ms}}]


def test_key_check_network_error_carries_no_original_exception(
    monkeypatch: pytest.MonkeyPatch,
    network_attempts: list[tuple[object, ...]],
    sentinel_key: str,
) -> None:
    with pytest.raises(GeminiKeyCheckError) as info:
        validate_gemini_key(_gemini_settings(monkeypatch, sentinel_key), timeout=1)
    assert info.value.__cause__ is None
    assert info.value.__context__ is None


def test_key_check_without_network_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
    network_attempts: list[tuple[object, ...]],
    sentinel_key: str,
) -> None:
    with pytest.raises(GeminiUnavailableError) as info:
        validate_gemini_key(_gemini_settings(monkeypatch, sentinel_key), timeout=1)
    assert network_attempts
    assert not leaks_secret(sentinel_key, str(info.value), repr(info.value))


def test_key_check_timeout_is_unavailable(
    monkeypatch: pytest.MonkeyPatch, sentinel_key: str
) -> None:
    # Accepts the connection (backlog) but never answers: the read times out.
    silent = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    silent.bind(("127.0.0.1", 0))
    silent.listen(1)
    host, port = silent.getsockname()
    try:
        with pytest.raises(GeminiUnavailableError):
            validate_gemini_key(
                _gemini_settings(monkeypatch, sentinel_key),
                timeout=0.3,
                base_url=f"http://{host}:{port}",
            )
    finally:
        silent.close()


# --- F16: callbacks and LangSmith (F16 spec §5). ---


class _Recorder(BaseCallbackHandler):
    def __init__(self) -> None:
        self.started = 0

    def on_chat_model_start(self, *args: object, **kwargs: object) -> None:
        self.started += 1


def test_fake_chat_passes_the_callbacks_to_the_model(monkeypatch: pytest.MonkeyPatch) -> None:
    recorder = _Recorder()
    chat = build_chat_model(_settings(monkeypatch, LLM_MODE="fake"), 0, callbacks=[recorder])
    chat.invoke("oi")
    assert recorder.started == 1


def test_gemini_chat_passes_the_callbacks_to_the_model(
    monkeypatch: pytest.MonkeyPatch,
    sentinel_key: str,
    network_attempts: list[tuple[object, ...]],
) -> None:
    recorder = _Recorder()
    settings = _settings(monkeypatch, LLM_MODE="gemini", GOOGLE_API_KEY=sentinel_key)
    chat = build_chat_model(settings, 0, callbacks=[recorder])
    assert list(chat.callbacks or []) == [recorder]
    assert network_attempts == []


@pytest.mark.parametrize("mode", ["fake", "gemini"])
def test_building_a_chat_model_turns_langsmith_off(
    monkeypatch: pytest.MonkeyPatch, langsmith_on_in_env: None, sentinel_key: str, mode: str
) -> None:
    settings = _settings(monkeypatch, LLM_MODE=mode, GOOGLE_API_KEY=sentinel_key)
    assert tracing_is_enabled() is True
    build_chat_model(settings, 0)
    assert tracing_is_enabled() is False
