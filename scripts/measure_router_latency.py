"""Measure where the router's time goes (README limitation 1; PRD §4 and §6 F04: p95 up to 3 s).

Routes the labeled messages of the F04 measurement with the real Gemini in variants that isolate
one cause each, plus a floor of minimal calls, and prints p50, p95, errors, tokens and accuracy
per variant. The application is not changed: each variant is a copy of the chat model the
application builds, with one option changed, inside the real `IntentRouter`.

    A      the chat model as the application builds it, with the SDK's own retries
    B      no SDK retries (`max_retries=0`): a failure is counted, with its HTTP code
    C      B with the model's thinking off (`thinking_budget=0`)
    floor  a minimal call (a short prompt and a one-word reply), configured like B

The variants run interleaved, message by message, so that a slow period of the service weighs on
all of them alike. Run from the repository root (the labeled set lives with the tests):

    uv run python -m scripts.measure_router_latency [--variants A,B,C,floor]

The settings come from the environment and the `.env`, as in the `chat`: the key, the Langfuse
keys and the model. A `GEMINI_CHAT_MODEL` in the `.env` wins over the code's default model, so
pass it on the command line to measure the default. The records go, one per line and as they are
made, to `.logs/router-latency-<UTC time>.jsonl` (or `--out`), so a run stopped midway keeps them.

Regra 26: one ceiling of model calls for the whole run, checked before the first call; each
message in a fresh context (only its own history); the pacing of the live router tests between
calls. The ceiling counts the calls LangChain makes: the SDK's own retries in variant A happen
inside one call, at most `max_retries` of them. Regra 14: in the records and the report an error
is only its type and HTTP code, never its text. The log goes through the masked logger of F01 and
keeps the SDK's INFO line for each of its own retries, with the provider's error message: it is
how those retries show. With both Langfuse keys (an addition to the `chat`-only tracing of ADR-002,
approved by the owner for this measurement on 2026-12-08), the generations go to Langfuse through
the masked tracer of F16. Data is synthetic (Regra 29).
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
import warnings
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.outputs import LLMResult
from tests.unit.router_labeled_set import (
    P50,
    P95,
    CallBudget,
    CallCeilingExceeded,
    LabeledCase,
    load_labeled_set,
    percentile,
)

from sustenido_sdr.config import ConfigError, LLMMode, Settings, load_settings
from sustenido_sdr.logging import configure_logging
from sustenido_sdr.providers import build_chat_model
from sustenido_sdr.router import IntentRouter, RouterUnavailableError
from sustenido_sdr.router.service import ROUTER_TEMPERATURE

VARIANTS = ("A", "B", "C")
FLOOR = "floor"
DEFAULT_SELECTION = "A,B,C,floor"
# 57 messages x 3 variants + 10 floor calls = 181 (Regra 26: the ceiling the owner approved).
MAX_RUN_MODEL_CALLS = 200
# The pacing of the live router tests (tests/unit/test_router_live.py), for a per-minute quota.
DEFAULT_MIN_INTERVAL_SECONDS = 6.5
# One floor call before message 0, 6, 12, ...: 10 calls over the 57 messages.
FLOOR_EVERY = 6
FLOOR_SYSTEM_PROMPT = "Responda apenas com a palavra ok."
FLOOR_MESSAGE = "oi"
# How deep the cause chain of an error is searched for its HTTP code.
MAX_CAUSE_DEPTH = 5
TAGS = ("router-latency",)
DEFAULT_OUT_DIR = Path(".logs")

EXIT_OK = 0
EXIT_FAILURE = 1

# What each variant changes in the chat model the application builds (A changes nothing).
VARIANT_OPTIONS: Mapping[str, Mapping[str, int]] = {
    "A": {},
    "B": {"max_retries": 0},
    "C": {"max_retries": 0, "thinking_budget": 0},
}


@dataclass(frozen=True)
class Variant:
    name: str
    router: IntentRouter


@dataclass(frozen=True)
class CallRecord:
    """One routing (or one floor call): its time, outcome and tokens. No message text."""

    variant: str
    case: int
    seconds: float
    ok: bool
    correct: bool | None
    model_calls: int
    error_type: str | None
    error_code: int | None
    input_tokens: int
    output_tokens: int
    reasoning_tokens: int


@dataclass(frozen=True)
class VariantSummary:
    name: str
    routings: int
    answered: int
    errors: Mapping[str, int]
    p50: float | None
    p95: float | None
    max: float | None
    accuracy: float | None
    extra_calls: int
    mean_input_tokens: float
    mean_output_tokens: float
    mean_reasoning_tokens: float


def http_code(error: BaseException) -> int | None:
    """The HTTP code of a provider error: on the error or on one of its causes, as the Gemini
    integration keeps the SDK's error, which holds the code, as the cause of its own."""
    seen: BaseException | None = error
    for _ in range(MAX_CAUSE_DEPTH):
        if seen is None:
            return None
        code = getattr(seen, "code", None)
        if isinstance(code, int):
            return code
        seen = seen.__cause__ or seen.__context__
    return None


class UsageRecorder(BaseCallbackHandler):
    """Adds up the tokens of the replies and keeps the type and HTTP code of a failed call."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.calls = 0
        self.input_tokens = 0
        self.output_tokens = 0
        self.reasoning_tokens = 0
        self.error_type: str | None = None
        self.error_code: int | None = None

    def on_llm_end(self, response: LLMResult, **kwargs: Any) -> None:
        self.calls += 1
        for generations in response.generations:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
                if not usage:
                    continue
                self.input_tokens += int(usage.get("input_tokens", 0))
                self.output_tokens += int(usage.get("output_tokens", 0))
                details = usage.get("output_token_details") or {}
                self.reasoning_tokens += int(details.get("reasoning", 0))

    def on_llm_error(self, error: BaseException, **kwargs: Any) -> None:
        self.calls += 1
        # Only the type and the code: the text of a provider error can carry the request.
        self.error_type = type(error).__name__
        self.error_code = http_code(error)


def _record(
    recorder: UsageRecorder,
    variant: str,
    case: int,
    seconds: float,
    *,
    ok: bool,
    correct: bool | None,
    model_calls: int,
) -> CallRecord:
    return CallRecord(
        variant=variant,
        case=case,
        seconds=seconds,
        ok=ok,
        correct=correct,
        model_calls=model_calls,
        error_type=None if ok else recorder.error_type,
        error_code=None if ok else recorder.error_code,
        input_tokens=recorder.input_tokens,
        output_tokens=recorder.output_tokens,
        reasoning_tokens=recorder.reasoning_tokens,
    )


def _timed_route(
    variant: Variant, index: int, case: LabeledCase, recorder: UsageRecorder, budget: CallBudget
) -> CallRecord:
    budget.wait_turn()
    recorder.reset()
    started = time.perf_counter()
    try:
        result = variant.router.route(case.message, case.history, case.awaiting)
    except RouterUnavailableError:
        seconds = time.perf_counter() - started
        budget.raise_if_exceeded()
        return _record(
            recorder,
            variant.name,
            index,
            seconds,
            ok=False,
            correct=None,
            model_calls=recorder.calls,
        )
    seconds = time.perf_counter() - started
    correct = frozenset(result.intents) == case.expected
    return _record(
        recorder,
        variant.name,
        index,
        seconds,
        ok=True,
        correct=correct,
        model_calls=result.model_calls,
    )


def _timed_floor(
    floor: Callable[[], None], index: int, recorder: UsageRecorder, budget: CallBudget
) -> CallRecord:
    budget.wait_turn()
    recorder.reset()
    started = time.perf_counter()
    ok = True
    try:
        floor()
    except CallCeilingExceeded:
        raise
    except Exception:  # noqa: BLE001 - provider boundary: the recorder kept the type and code
        ok = False
    seconds = time.perf_counter() - started
    return _record(recorder, FLOOR, index, seconds, ok=ok, correct=None, model_calls=recorder.calls)


def measure(
    cases: Sequence[LabeledCase],
    variants: Sequence[Variant],
    recorder: UsageRecorder,
    budget: CallBudget,
    *,
    floor: Callable[[], None] | None = None,
    floor_every: int = FLOOR_EVERY,
    on_record: Callable[[CallRecord], None] | None = None,
) -> list[CallRecord]:
    """Route each case once per variant, message by message, with a floor call every
    `floor_every` messages. `on_record` gets each record as it is made, so a run stopped midway
    (the ceiling, Ctrl+C, the machine out of memory) keeps what it measured."""
    out: list[CallRecord] = []

    def keep(record: CallRecord) -> None:
        out.append(record)
        if on_record is not None:
            on_record(record)

    for index, case in enumerate(cases):
        if floor is not None and index % floor_every == 0:
            keep(_timed_floor(floor, index, recorder, budget))
        for variant in variants:
            keep(_timed_route(variant, index, case, recorder, budget))
    return out


class RecordFile:
    """JSON lines: the run's settings first, then one record per line, flushed as it is made."""

    def __init__(self, path: Path, run: Mapping[str, Any]) -> None:
        self._path = path
        self._run = run

    def __enter__(self) -> RecordFile:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self._path.open("w", encoding="utf-8")
        self._line({"run": dict(self._run)})
        return self

    def __exit__(self, *exc_info: object) -> None:
        self._file.close()

    def _line(self, item: Mapping[str, Any]) -> None:
        self._file.write(json.dumps(item) + "\n")
        self._file.flush()

    def write(self, record: CallRecord) -> None:
        self._line(as_json(record))


def load_records(path: Path) -> list[CallRecord]:
    """The records of a run file, without its first line (the run's settings)."""
    lines = path.read_text(encoding="utf-8").splitlines()[1:]
    return [CallRecord(**json.loads(line)) for line in lines if line.strip()]


def floor_probe(model: BaseChatModel) -> Callable[[], None]:
    """A minimal call: a short instruction, a short message and a one-word reply."""
    request = [SystemMessage(content=FLOOR_SYSTEM_PROMPT), HumanMessage(content=FLOOR_MESSAGE)]

    def call() -> None:
        model.invoke(request)

    return call


def _mean(values: Sequence[int]) -> float:
    return sum(values) / len(values) if values else 0.0


def summarize(name: str, records: Sequence[CallRecord]) -> VariantSummary:
    """Latency, accuracy and tokens over the calls that answered; errors counted by HTTP code.

    A routing without a model call (the customer only answered what Morgana asked) has no
    latency to measure and is left out of the times."""
    mine = [record for record in records if record.variant == name]
    answered = [record for record in mine if record.ok]
    timed = [record.seconds for record in answered if record.model_calls > 0]
    scored = [record.correct for record in answered if record.correct is not None]
    errors = Counter(
        str(record.error_code if record.error_code is not None else record.error_type)
        for record in mine
        if not record.ok
    )
    return VariantSummary(
        name=name,
        routings=len(mine),
        answered=len(answered),
        errors=dict(errors),
        p50=percentile(timed, P50) if timed else None,
        p95=percentile(timed, P95) if timed else None,
        max=max(timed) if timed else None,
        accuracy=sum(scored) / len(scored) if scored else None,
        extra_calls=sum(1 for record in answered if record.model_calls > 1),
        mean_input_tokens=_mean([record.input_tokens for record in answered]),
        mean_output_tokens=_mean([record.output_tokens for record in answered]),
        mean_reasoning_tokens=_mean([record.reasoning_tokens for record in answered]),
    )


def _seconds(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}s"


def report(summaries: Sequence[VariantSummary]) -> str:
    header = (
        f"{'variant':<8}{'calls':>6}{'ok':>5}  {'errors':<16}{'p50':>8}{'p95':>8}{'max':>8}"
        f"{'accuracy':>10}{'extra':>7}  tokens in/out/reasoning (mean)"
    )
    lines = [header]
    for item in summaries:
        errors = ",".join(f"{code}x{count}" for code, count in sorted(item.errors.items())) or "-"
        accuracy = "-" if item.accuracy is None else f"{item.accuracy:.1%}"
        lines.append(
            f"{item.name:<8}{item.routings:>6}{item.answered:>5}  {errors:<16}"
            f"{_seconds(item.p50):>8}{_seconds(item.p95):>8}{_seconds(item.max):>8}"
            f"{accuracy:>10}{item.extra_calls:>7}  "
            f"{item.mean_input_tokens:.0f}/{item.mean_output_tokens:.0f}/"
            f"{item.mean_reasoning_tokens:.0f}"
        )
    return "\n".join(lines)


def as_json(record: CallRecord) -> Mapping[str, Any]:
    return asdict(record)


def build_variant_models(
    settings: Settings, names: Sequence[str], callbacks: Sequence[BaseCallbackHandler]
) -> dict[str, BaseChatModel]:
    """The router's chat model as the application builds it, copied once per variant with that
    variant's options. The options are read on each call, so a copy is enough."""
    base = build_chat_model(settings, ROUTER_TEMPERATURE, callbacks)
    return {
        name: base.model_copy(update={**VARIANT_OPTIONS[name], "tags": [*TAGS, f"variant-{name}"]})
        for name in names
    }


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.measure_router_latency",
        description="Measure where the router's time goes (README limitation 1).",
    )
    parser.add_argument(
        "--variants",
        default=DEFAULT_SELECTION,
        help=f"comma-separated, from {', '.join((*VARIANTS, FLOOR))} (default: all)",
    )
    parser.add_argument("--min-interval", type=float, default=DEFAULT_MIN_INTERVAL_SECONDS)
    parser.add_argument("--max-calls", type=int, default=MAX_RUN_MODEL_CALLS)
    parser.add_argument("--out", type=Path, default=None, help="JSON lines file for the records")
    args = parser.parse_args(argv)
    selection = [name.strip() for name in args.variants.split(",") if name.strip()]
    unknown = sorted(set(selection) - {*VARIANTS, FLOOR})
    if unknown:
        parser.error(f"unknown variants: {', '.join(unknown)}")
    args.selection = selection
    return args


def _quiet() -> None:
    # The routing line of each call and the SDK's warning that the model ignores the temperature
    # (README limitation 9) would bury the report; errors still show.
    logging.getLogger("sustenido_sdr.router").setLevel(logging.WARNING)
    warnings.filterwarnings("ignore", category=UserWarning, module="langchain_google_genai")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    try:
        settings = load_settings()
    except ConfigError as error:
        print(error.message, file=sys.stderr)
        return EXIT_FAILURE
    if settings.llm_mode is not LLMMode.GEMINI:
        print("Set LLM_MODE=gemini: the measurement needs the real model.", file=sys.stderr)
        return EXIT_FAILURE
    cases = load_labeled_set().labeled
    routed = [name for name in VARIANTS if name in args.selection]
    with_floor = FLOOR in args.selection
    floor_calls = len(range(0, len(cases), FLOOR_EVERY)) if with_floor else 0
    planned = len(cases) * len(routed) + floor_calls
    if planned > args.max_calls:
        print(f"{planned} calls planned, over the ceiling of {args.max_calls}.", file=sys.stderr)
        return EXIT_FAILURE
    configure_logging(settings)
    _quiet()

    recorder = UsageRecorder()
    budget = CallBudget(ceiling=args.max_calls, min_interval=args.min_interval)
    tracer = None
    callbacks: list[BaseCallbackHandler] = [budget, recorder]
    if settings.tracing_enabled:
        from sustenido_sdr.tracing import build_tracer
        from sustenido_sdr.tracing.logs import quiet_sdk_logs

        quiet_sdk_logs()
        tracer = build_tracer(settings)
        callbacks.extend(tracer.callbacks)
    models = build_variant_models(
        settings, sorted({*routed, *(("B",) if with_floor else ())}), callbacks
    )
    variants = [Variant(name, IntentRouter(models[name])) for name in routed]
    floor = None
    if with_floor:
        floor_model = models["B"].model_copy(update={"tags": [*TAGS, f"variant-{FLOOR}"]})
        floor = floor_probe(floor_model)
    print(
        f"{planned} calls ({len(cases)} messages x {len(routed)} variants + {floor_calls} floor), "
        f"{args.min_interval:g} s apart; model {settings.chat_model}; "
        f"Langfuse {'on' if tracer is not None else 'off'}.",
        flush=True,
    )

    started = datetime.now(UTC)
    out = args.out or DEFAULT_OUT_DIR / f"router-latency-{started:%Y%m%dT%H%M%SZ}.jsonl"
    run = {
        "started_utc": started.isoformat(),
        "model": settings.chat_model,
        "min_interval_seconds": args.min_interval,
        "variants": args.selection,
    }
    print(f"Records: {out}", flush=True)
    records: list[CallRecord] = []
    code = EXIT_OK
    with RecordFile(out, run) as sink:
        try:
            records = measure(cases, variants, recorder, budget, floor=floor, on_record=sink.write)
        except CallCeilingExceeded as error:
            print(f"Stopped: {error}.", file=sys.stderr)
            records = load_records(out)
            code = EXIT_FAILURE
        finally:
            if tracer is not None:
                tracer.shutdown()
    names = [*routed, *((FLOOR,) if with_floor else ())]
    print(report([summarize(name, records) for name in names]))
    return code


if __name__ == "__main__":
    sys.exit(main())
