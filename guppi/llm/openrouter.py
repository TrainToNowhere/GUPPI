"""The one way out of the machine — and it never opens by itself.

Everything else here runs on the graphics card in this room. That is the point
of the app, and it is also its limit: a 4B model on 4 GB of VRAM understands a
sentence, but a wiki entry of 40 000 characters is beyond it — not wrong, just
slow enough that nobody waits for it (measured: 317 601 characters took 3.2
minutes in 18 parts).

So there is one door, and it has three locks:

* a key must be stored (no key, no call),
* the switch must be on (off by default, even with a key),
* and the input must be longer than the threshold (a normal capture is never
  sent, however the switch is set).

What goes out is exactly the prompt that would have gone to the local model —
nothing more, no file names, no database. What comes back is written to the
inference log like any other answer, with the model id carrying the provider,
so the dashboard shows how much of the work left the house.

The API is OpenAI-compatible (POST /chat/completions), which is why this file is
short: it speaks the same two calls the local client speaks and nothing else.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Callable, TypeVar

import requests
from pydantic import BaseModel, ValidationError

from guppi.llm.client import LlmClient, SchemaValidationFailed, log_inference

T = TypeVar("T", bound=BaseModel)

log = logging.getLogger(__name__)

BASE_URL = "https://openrouter.ai/api/v1/chat/completions"
# Connect fast (a wrong network should not hang a capture), then wait: a merge
# round over a long meeting legitimately takes minutes.
TIMEOUT = (15, 900)
# The remote model does not need to be asked twice for the same thing; a
# temperature of 0 is what the local client uses for schema work too.
TEMPERATURE = 0

# Answers that have no business running long get a ceiling. Without one only the
# model's window stops them: in the E125 bench colibri wrote one Ask answer past
# 10,000 tokens, ten minutes of CPU while the queue waited, and kept writing after
# the caller was gone. Real Ask answers stayed at 1,044 tokens at most. An answer
# that reaches the ceiling ends as AnswerCut, which the chat offers to retry.
MAX_TOKENS: dict[str, int] = {"ask_answer": 4096}


class OpenRouterError(RuntimeError):
    """Raised when the call did not produce an answer: no key, HTTP error,
    unreadable body. The caller falls back to the local model on this."""


class AnswerCut(OpenRouterError):
    """The answer stopped at the model's length limit (finish_reason "length")."""


class EngineUnreachable(OpenRouterError):
    """The server is not there for now: nothing listens, the connection broke
    off mid-answer, or it said it is busy (429) or cannot reach its engine
    (502, 503). Waiting may help — the worker keeps the capture for a later
    run (worker.EngineWaiting). A wrong key, model or certificate is no such
    case: those answers stay plain errors."""


# 429: busy (colibri: "Timed out waiting for the inference engine", seen on the
# user's log 2026-11-25); 502/503: a proxy or server whose engine is not up.
_UNREACHABLE_STATUS = frozenset({429, 502, 503})


def _request_failed(error: Exception) -> OpenRouterError:
    """The client error for a failed request: unreachable where waiting may help."""
    message = f"{type(error).__name__}: {error}"
    if isinstance(error, (requests.exceptions.SSLError, requests.exceptions.ProxyError)):
        return OpenRouterError(message)
    if isinstance(error, (requests.ConnectionError, requests.exceptions.ChunkedEncodingError)):
        return EngineUnreachable(message)
    return OpenRouterError(message)


def _status_failed(response) -> OpenRouterError:
    # The body says what is wrong (bad key, no credit, unknown model) — worth
    # keeping, but short: it ends up in a log line.
    message = f"HTTP {response.status_code}: {response.text[:300]}"
    if response.status_code in _UNREACHABLE_STATUS:
        return EngineUnreachable(message)
    return OpenRouterError(message)


def _cost(usage: dict) -> float | None:
    """What OpenRouter charged for the call (usage.cost, USD). Missing or not a
    number -> None: unknown is not free, and nothing is estimated."""
    cost = usage.get("cost")
    if isinstance(cost, bool) or not isinstance(cost, (int, float)):
        return None
    return float(cost)


def _phases(stats: dict) -> dict:
    return {"prompt_ms": stats.get("prompt_ms"), "generation_ms": stats.get("generation_ms")}


class OpenRouterClient(LlmClient):
    """Talks to OpenRouter's chat-completions endpoint.

    The `model` argument of the interface is ignored on purpose: a local model
    name ("qwen3.5:4b") means nothing to a provider. Which remote model answers
    is the setting `openrouter_model`, so the two namespaces cannot be mixed up.
    """

    # Where the calls go. A subclass that speaks the same protocol to another
    # server (llm/colibri.py) sets its own.
    url = BASE_URL
    timeout = TIMEOUT
    # Whether the schema goes out as `response_format`. An engine that cannot
    # enforce one refuses the whole request (llm/colibri.py).
    send_schema = True
    # Whether a stream's timing is an engine's prompt and writing phase. Not
    # here: the first byte from OpenRouter also carries the network and the
    # provider's queue. colibri, on this machine, says yes.
    measures_phases = False

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise OpenRouterError("no API key")
        if not model:
            raise OpenRouterError("no model chosen")
        self._api_key = api_key
        self._model = model

    # --- transport --------------------------------------------------------

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _payload(
        self,
        messages: list[dict],
        schema: dict | None = None,
        stream: bool = False,
        think: bool = False,
        max_tokens: int | None = None,
    ) -> dict:
        payload: dict = {
            "model": self._model,
            "messages": messages,
            # Reasoning tokens are billed and buy nothing where a schema already
            # says what the answer must look like (same rule as the local client).
            "temperature": TEMPERATURE,
        }
        if schema is not None and self.send_schema:
            # A hint, not a guarantee: providers that support it enforce the
            # shape, the others at least see it. Validation happens here either
            # way, so a provider that ignores it cannot break a capture.
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "answer", "schema": schema},
            }
        if stream:
            payload["stream"] = True
        if max_tokens is not None:
            payload["max_tokens"] = max_tokens
        payload.update(self._extra(stream=stream, think=think))
        return payload

    def _json_of(self, content: str) -> str:
        """The JSON in an answer. OpenRouter's answer is the JSON itself."""
        return content

    def _extra(self, stream: bool, think: bool) -> dict:
        """Fields only one server understands. OpenRouter needs none: it sends
        the usage of a stream unasked, and `think` is not passed on (reasoning
        tokens are billed and buy nothing here)."""
        return {}

    def _post(self, payload: dict) -> dict:
        try:
            response = requests.post(
                self.url, headers=self._headers(), json=payload, timeout=self.timeout
            )
        except requests.RequestException as error:
            raise _request_failed(error) from error
        return self._checked(response)

    def _checked(self, response) -> dict:
        if response.status_code != 200:
            raise _status_failed(response)
        try:
            return response.json()
        except ValueError as error:
            raise OpenRouterError(f"unreadable answer: {error}") from error

    def _completions(self, payload: dict) -> tuple[str, dict]:
        body = self._post(payload)
        try:
            text = body["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as error:
            raise OpenRouterError(f"no answer in the response: {body}") from error
        usage = body.get("usage") or {}
        return text, {
            "prompt_tokens": usage.get("prompt_tokens"),
            "output_tokens": usage.get("completion_tokens"),
            "cost_usd": _cost(usage),
            "prompt_ms": None,
            "generation_ms": None,
            "cut": (body["choices"][0] or {}).get("finish_reason") == "length",
        }

    # --- the two calls the interface asks for -----------------------------

    def generate(
        self,
        feature: str,
        system: str,
        user: str,
        model: str,  # ignored: a local model name means nothing to a provider
        think: bool = False,
        on_token: Callable[[str], None] | None = None,
    ) -> str:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        started = time.monotonic()
        if on_token is not None:
            try:
                text, stats = self._streamed(messages, on_token, think, MAX_TOKENS.get(feature))
            except Exception as error:
                # A stream that broke after it started was still paid for: log
                # what is known (no cost when the usage event never came).
                partial = getattr(error, "partial_stats", None)
                if partial is not None:
                    log_inference(
                        feature,
                        self.label(),
                        int((time.monotonic() - started) * 1000),
                        partial["prompt_tokens"],
                        partial["output_tokens"],
                        cost_usd=partial["cost_usd"],
                        **_phases(partial),
                    )
                raise
        else:
            text, stats = self._completions(self._payload(messages, think=think, max_tokens=MAX_TOKENS.get(feature)))
        log_inference(
            feature,
            self.label(),
            int((time.monotonic() - started) * 1000),
            stats["prompt_tokens"],
            stats["output_tokens"],
            cost_usd=stats["cost_usd"],
            **_phases(stats),
        )
        if stats.get("cut"):
            # The context (or a token limit) was full: the server ends such a
            # stream normally, [DONE] and all. A meeting page cut there would
            # be saved as if whole (qwen3-coder-30b served 16384, 2026-11-27).
            raise AnswerCut(
                f"the answer was cut off at the model's length limit after {len(text)} characters"
            )
        return text

    def label(self) -> str:
        """How this call appears in the inference log: the provider is part of
        the model name, so a glance at the dashboard says where it ran."""
        return f"openrouter/{self._model}"


    def _streamed(
        self,
        messages: list[dict],
        on_token: Callable[[str], None],
        think: bool = False,
        max_tokens: int | None = None,
    ) -> tuple[str, dict]:
        """Server-sent events, one JSON object per line.

        Only `content` is passed on: reasoning arrives in its own field and
        never belongs in a chat bubble. The last event carries the usage.
        """
        return self._read_stream(self._payload(messages, stream=True, think=think, max_tokens=max_tokens), on_token)

    def _read_stream(
        self, payload: dict, on_token: Callable[[str], None] | None
    ) -> tuple[str, dict]:
        """Post a streamed request and read it to the end.

        Where the class measures phases, the time to the first delta (answer or
        reasoning) is the prompt phase, and the time from there to the last
        delta is the writing phase.
        """
        posted = time.monotonic()
        try:
            response = requests.post(
                self.url,
                headers=self._headers(),
                json=payload,
                timeout=self.timeout,
                stream=True,
            )
        except requests.RequestException as error:
            raise _request_failed(error) from error
        if response.status_code != 200:
            raise _status_failed(response)
        parts: list[str] = []
        stats = {"prompt_tokens": None, "output_tokens": None, "cost_usd": None, "prompt_ms": None,
                 "generation_ms": None, "cut": False}
        first = last = None
        done = False
        try:
            with response:
                for raw in response.iter_lines():
                    if not raw:
                        continue
                    line = raw.decode("utf-8") if isinstance(raw, bytes) else raw
                    if line.startswith("data:"):
                        line = line[5:].strip()
                    if not line:
                        continue
                    if line == "[DONE]":
                        done = True
                        break
                    try:
                        event = json.loads(line)
                    except ValueError:
                        continue
                    choices = event.get("choices") or [dict()]
                    if (choices[0] or dict()).get("finish_reason") == "length":
                        stats["cut"] = True
                    delta = (choices[0] or dict()).get("delta") or dict()
                    piece = delta.get("content") or ""
                    if piece or delta.get("reasoning_content") or delta.get("reasoning"):
                        last = time.monotonic()
                        first = last if first is None else first
                    if piece:
                        parts.append(piece)
                        if on_token is not None:
                            on_token(piece)
                    usage = event.get("usage")
                    if usage:
                        stats["prompt_tokens"] = usage.get("prompt_tokens")
                        stats["output_tokens"] = usage.get("completion_tokens")
                        stats["cost_usd"] = _cost(usage)
        except requests.RequestException as error:
            # The server went away mid-answer (colibri stopped, 2026-11-25).
            failed = _request_failed(error)
            failed.partial_stats = stats  # type: ignore[attr-defined]  # for generate's log line
            raise failed from error
        except Exception as error:
            error.partial_stats = stats  # type: ignore[attr-defined]  # for generate's log line
            raise
        if not done:
            # A stream that stops without its [DONE] was cut off. colibri closes a
            # committed stream silently when its engine fails (its `_fail`, #597):
            # read as finished, that became a blank answer after minutes of
            # waiting (capture 125, 2026-11-26) — or would keep half an answer as
            # if it were whole. A plain error, not EngineUnreachable: an engine
            # that fails on one request every time would hold the queue forever.
            failed = OpenRouterError(
                f"the stream ended without [DONE] after {len(''.join(parts))} characters"
                " — the server stopped mid-answer"
            )
            failed.partial_stats = stats  # type: ignore[attr-defined]  # for generate's log line
            raise failed
        if self.measures_phases and first is not None:
            stats["prompt_ms"] = int((first - posted) * 1000)
            stats["generation_ms"] = int((last - first) * 1000)
        return "".join(parts), stats

    def structured(self, feature: str, system: str, user: str, schema: type[T], model: str) -> T:
        """Schema-constrained answer, validated here and repaired once.

        The schema goes out as `response_format` too, but a provider may ignore
        it — so the answer is validated exactly as the local client validates
        it, with the same single repair round.
        """
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        started = time.monotonic()
        retries = 0
        content, stats = self._completions(
            self._payload(messages, schema=schema.model_json_schema())
        )
        try:
            result = schema.model_validate_json(self._json_of(content))
        except ValidationError as first_error:
            retries = 1
            messages += [
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": f"Your JSON failed validation:\n{first_error}\nReturn corrected JSON only.",
                },
            ]
            try:
                content, again = self._completions(
                    self._payload(messages, schema=schema.model_json_schema())
                )
            except Exception:
                # The first round was paid for even though the repair failed.
                log_inference(
                    feature, self.label(), int((time.monotonic() - started) * 1000),
                    stats["prompt_tokens"], stats["output_tokens"], retries, stats["cost_usd"],
                    **_phases(stats),
                )
                raise
            exact = stats["cost_usd"] is not None and again["cost_usd"] is not None
            for key in stats:
                if stats.get(key) is not None or again.get(key) is not None:
                    stats[key] = (stats.get(key) or 0) + (again.get(key) or 0)
            if not exact:
                stats["cost_usd"] = None  # a partial sum would pass for the exact cost
            try:
                result = schema.model_validate_json(self._json_of(content))
            except ValidationError as second_error:
                log_inference(
                    feature, self.label(), int((time.monotonic() - started) * 1000),
                    stats["prompt_tokens"], stats["output_tokens"], retries, stats["cost_usd"],
                    **_phases(stats),
                )
                raise SchemaValidationFailed(str(second_error)) from second_error
        log_inference(
            feature, self.label(), int((time.monotonic() - started) * 1000),
            stats["prompt_tokens"], stats["output_tokens"], retries, stats["cost_usd"],
            **_phases(stats),
        )
        return result

# At this many characters the local model stops being a patient option. A
# capture, a question, a normal entry stays far below it — 20 000 characters is
# about ten pages, or one long meeting with its screenshots.
DEFAULT_MIN_CHARS = 20000


def settings_state() -> tuple[bool, str, str, int]:
    """(switched on, key, model, threshold) — read fresh on every call.

    Read per call on purpose: the settings are the only place this is decided,
    and a change must apply to the next message without a restart.
    """
    from guppi.services import settings

    on = (settings.get("openrouter_enabled") or "0") == "1"
    key = (settings.get("openrouter_api_key") or "").strip()
    model = (settings.get("openrouter_model") or "").strip()
    try:
        minimum = int(settings.get("openrouter_min_chars") or DEFAULT_MIN_CHARS)
    except ValueError:
        minimum = DEFAULT_MIN_CHARS
    return on, key, model, max(0, minimum)


def client_for_model(model: str) -> OpenRouterClient | None:
    """A cloud client for one explicitly chosen feature model.

    The long-input threshold and switch do not apply here: the user picked this
    model for a named job (currently RESEARCH). The API key is still required.
    """
    from guppi.services import settings

    key = (settings.get("openrouter_api_key") or "").strip()
    model = (model or "").strip()
    if not key or not model:
        return None
    return OpenRouterClient(key, model)


def client_if_wanted(text: str) -> OpenRouterClient | None:
    """The cloud client for this input, or None to stay on this machine.

    All three locks have to be open — nothing is sent because a key exists.
    """
    on, key, model, minimum = settings_state()
    if not on or not key or not model:
        return None
    if len(text) < minimum:
        return None
    return OpenRouterClient(key, model)


def state() -> str:
    """Which lock decides right now, ignoring the input — what the settings show."""
    on, key, model, _ = settings_state()
    if not on:
        return "off"
    if not key:
        return "no key"
    if not model:
        return "no model"
    return "in use"


# The provider's own model list — public, no key needed. Read once an hour: it
# changes weekly, not per call. Two consumers share the cache: the settings
# dropdown (names, providers, prices) and the typo advisor (ids).
MODELS_URL = "https://openrouter.ai/api/v1/models"
MODEL_CACHE_SECONDS = 3600
# Opening the settings must not wait for a slow provider: the window builds from
# the cache and asks for a fresh list in the background. This is the cap for
# that background request.
CATALOG_TIMEOUT = (4, 10)
_model_cache: tuple[float, list[dict]] | None = None


@dataclass(frozen=True)
class ModelInfo:
    """One model as the picker needs it: id, readable name, price per 1M."""

    id: str
    name: str
    provider: str
    created: int
    prompt_cost: float | None
    completion_cost: float | None

    @property
    def short_name(self) -> str:
        """The provider is displayed separately; "Anthropic: Claude…" is not."""
        return self.name.split(": ", 1)[-1].strip() or self.id


# The providers the settings offer, in the order the user asked for them. Meta
# appears under two ids in OpenRouter's catalogue.
PROVIDER_PREFIXES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Anthropic", ("anthropic/",)),
    ("OpenAI", ("openai/",)),
    ("Google", ("google/",)),
    ("DeepSeek", ("deepseek/",)),
    ("Meta", ("meta/", "meta-llama/")),
    ("MiniMax", ("minimax/",)),
    ("MoonshotAI", ("moonshotai/",)),
    ("Qwen", ("qwen/",)),
)
MODELS_PER_PROVIDER = 5


def _per_million(value) -> float | None:
    """OpenRouter quotes dollars per token; the UI reads clearer per 1M."""
    try:
        return float(value) * 1_000_000
    except (TypeError, ValueError):
        return None


def refresh_models(force: bool = False) -> list[dict]:
    """The raw catalogue, from cache if fresh, otherwise fetched.

    A failed fetch keeps the previous catalogue; offline is not a reason to
    empty the dropdown under the user's cursor.
    """
    global _model_cache
    if (
        not force
        and _model_cache is not None
        and time.monotonic() - _model_cache[0] < MODEL_CACHE_SECONDS
    ):
        return list(_model_cache[1])
    try:
        response = requests.get(MODELS_URL, timeout=CATALOG_TIMEOUT)
        response.raise_for_status()
        entries = [entry for entry in response.json()["data"] if isinstance(entry, dict)]
    except Exception:  # noqa: BLE001 — offline is not an error, just no fresh list
        return list(_model_cache[1]) if _model_cache is not None else []
    if entries:
        _model_cache = (time.monotonic(), entries)
    return entries


def cached_models() -> list[dict]:
    """What the picker can show right now, without a network call."""
    return list(_model_cache[1]) if _model_cache is not None else []


def known_models() -> list[str]:
    """Every model id the provider offers, or [] when it cannot be reached."""
    return [
        str(entry["id"])
        for entry in refresh_models()
        if entry.get("id")
    ]


def newest_models(
    entries: list[dict] | None = None, per_provider: int = MODELS_PER_PROVIDER
) -> list[ModelInfo]:
    """Five newest models per requested provider, with the list price.

    Batch and free variants are left out: they are the same model with a
    different settlement, and two rows with one name would make the picker
    longer without offering another choice.
    """
    if entries is None:
        entries = cached_models()
    picked: list[ModelInfo] = []
    for provider, prefixes in PROVIDER_PREFIXES:
        rows = []
        for entry in entries:
            model_id = str(entry.get("id") or "")
            if not model_id or ":" in model_id:
                continue
            if not any(model_id.startswith(prefix) for prefix in prefixes):
                continue
            rows.append(entry)
        rows.sort(key=lambda entry: int(entry.get("created") or 0), reverse=True)
        for entry in rows[:per_provider]:
            pricing = entry.get("pricing") or {}
            picked.append(
                ModelInfo(
                    id=str(entry["id"]),
                    name=str(entry.get("name") or entry["id"]),
                    provider=provider,
                    created=int(entry.get("created") or 0),
                    prompt_cost=_per_million(pricing.get("prompt")),
                    completion_cost=_per_million(pricing.get("completion")),
                )
            )
    return picked


def format_cost(amount: float | None) -> str:
    """A price per 1M tokens as it belongs in a dropdown row."""
    if amount is None:
        return "?"
    if amount >= 0.1:
        return f"${amount:.2f}"
    if amount >= 0.01:
        return f"${amount:.3f}"
    return f"${amount:.4f}"


def suggest_model(model: str) -> str | None:
    """What the typed id probably meant.

    "depseek/deepseek-v4.1-flash-1017" is one letter away from a model that
    exists, and that one letter made every large input fall back to the local
    model without a word. A suggestion is worth more than an error message here.
    """
    import difflib

    names = known_models()
    if not names or model in names:
        return None
    match = difflib.get_close_matches(model, names, n=1, cutoff=0.8)
    return match[0] if match else None
