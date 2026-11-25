"""LLM provider abstraction (§5): thin interface + Ollama implementation.

structured() enforces the schema twice: constrained decoding via Ollama's
`format` parameter AND pydantic validation afterwards, with exactly ONE repair
retry that feeds the validation error back to the model. Every call is written
to inference_log (lesson learned #9).

Reasoning models (qwen3) think before answering unless told not to. Measured on
the target-class CPU, that costs ~3x the wall clock and buys nothing where a
JSON schema already dictates the output, so thinking is OFF by default and only
the rare, non-interactive quality generations opt back in.
"""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from guppi.db.engine import session
from guppi.db.models import InferenceLog

T = TypeVar("T", bound=BaseModel)

log = logging.getLogger(__name__)

DEFAULT_NUM_CTX = 8192
# What the user picked in the settings. Every call asks for the same window on
# purpose: Ollama keeps one runner per (model, options) pair, so mixing widths
# would reload the model between two calls of the same capture.
CONTEXT_CHOICES = (2048, 4096, 8192, 16384, 32768)


def default_num_ctx() -> int:
    """The configured context window — the knob that decides how much of a
    model fits on the graphics card. A smaller window means less KV cache and
    therefore more layers in VRAM, which is the usual reason a local answer
    crawls (see the README)."""
    from guppi.services import settings

    try:
        value = int(settings.get("num_ctx") or DEFAULT_NUM_CTX)
    except ValueError:
        return DEFAULT_NUM_CTX
    return value if value in CONTEXT_CHOICES else DEFAULT_NUM_CTX


class SchemaValidationFailed(Exception):
    """Raised when the model output still fails validation after the repair retry."""


class LlmClient(ABC):
    @abstractmethod
    def generate(
        self,
        feature: str,
        system: str,
        user: str,
        model: str,
        think: bool = False,
        on_token: Callable[[str], None] | None = None,
        num_ctx: int | None = None,
    ) -> str:
        """Free-text completion. think=True only for rare quality tasks (§4).

        With on_token the answer is streamed: every chunk is handed over as it
        arrives AND the full text is still returned, so callers that ignore the
        stream behave exactly as before.

        num_ctx widens the context window for the one input that can exceed it:
        a meeting transcript. Ollama silently drops what does not fit, so a
        caller with a long input has to ask for the room it needs.
        """

    @abstractmethod
    def structured(self, feature: str, system: str, user: str, schema: type[T], model: str) -> T:
        """Schema-constrained completion, validated; one repair retry. Never thinks."""


def log_inference(
    feature: str,
    model: str,
    duration_ms: int,
    prompt_tokens: int | None,
    output_tokens: int | None,
    validation_retries: int = 0,
    cost_usd: float | None = None,
    prompt_ms: int | None = None,
    generation_ms: int | None = None,
) -> None:
    with session() as s:
        s.add(
            InferenceLog(
                feature=feature,
                model=model,
                duration_ms=duration_ms,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                validation_retries=validation_retries,
                cost_usd=cost_usd,
                prompt_ms=prompt_ms,
                generation_ms=generation_ms,
            )
        )


def _ms(nanoseconds) -> int | None:
    """Ollama's durations are nanoseconds; missing stays unknown."""
    return None if nanoseconds is None else int(nanoseconds) // 1_000_000


def _ollama_stats(answer) -> dict:
    """Tokens and the two phases of one Ollama answer: reading the prompt
    (`prompt_eval_*`) and writing the answer (`eval_*`). Loading the model is
    neither — it stays in the whole time only."""
    return {
        "prompt_tokens": answer.get("prompt_eval_count"),
        "output_tokens": answer.get("eval_count"),
        "prompt_ms": _ms(answer.get("prompt_eval_duration")),
        "generation_ms": _ms(answer.get("eval_duration")),
    }


class OllamaClient(LlmClient):
    def __init__(self, base_url: str):
        import ollama

        self._client = ollama.Client(host=base_url)
        self._thinking_capable: dict[str, bool] = {}

    def _supports_thinking(self, model: str) -> bool:
        """Passing `think: true` to a model without the capability is an error,
        so that direction asks first. `think: false` is accepted by every model
        (thinking or not) and is always sent as-is — see _chat."""
        if model not in self._thinking_capable:
            try:
                capabilities = self._client.show(model).get("capabilities") or []
            except Exception:  # noqa: BLE001 — an unreachable/unknown model fails in _chat with a better message
                return False
            self._thinking_capable[model] = "thinking" in capabilities
        return self._thinking_capable[model]

    def _chat(
        self,
        messages: list[dict],
        model: str,
        format: dict | None = None,
        think: bool = False,
        on_token: Callable[[str], None] | None = None,
        num_ctx: int | None = None,
    ) -> tuple[str, dict]:
        # think=False is accepted by every model, capable or not, so it is
        # always sent explicitly — the API is only probed for capability when
        # thinking is actually being requested.
        extra = {} if think and not self._supports_thinking(model) else {"think": think}
        if on_token is not None:
            return self._stream_chat(messages, model, extra, on_token, num_ctx)
        response = self._client.chat(
            model=model,
            messages=messages,
            format=format,
            options=(
                # num_predict=-1 is Ollama's "until the context is full":
                # nowhere in the app is a model's answer cut to a token count.
                {"temperature": 0, "num_ctx": num_ctx or default_num_ctx(), "num_predict": -1}
                if format
                else {"num_ctx": num_ctx or default_num_ctx(), "num_predict": -1}
            ),
            **extra,
        )
        return response["message"]["content"], _ollama_stats(response)

    def _stream_chat(
        self,
        messages: list[dict],
        model: str,
        extra: dict,
        on_token: Callable[[str], None],
        num_ctx: int | None = None,
    ) -> tuple[str, dict]:
        """Chunked variant of _chat, for free text only.

        Streamed here means *displayed while it is written* — the caller still
        gets the whole answer, and the inference log still gets one row with the
        totals from the final chunk. Only `content` is passed on: a thinking
        model streams its reasoning in `thinking`, which never belongs in a chat
        bubble. Schema-constrained calls are deliberately not streamable —
        partial JSON cannot be validated or shown.
        """
        parts: list[str] = []
        stats = {"prompt_tokens": None, "output_tokens": None, "prompt_ms": None, "generation_ms": None}
        for chunk in self._client.chat(
            model=model,
            messages=messages,
            options={"num_ctx": num_ctx or default_num_ctx(), "num_predict": -1},
            stream=True,
            **extra,
        ):
            piece = chunk["message"]["content"] or ""
            if piece:
                parts.append(piece)
                on_token(piece)
            if chunk.get("done"):
                stats = _ollama_stats(chunk)
        return "".join(parts), stats

    def generate(
        self,
        feature: str,
        system: str,
        user: str,
        model: str,
        think: bool = False,
        on_token: Callable[[str], None] | None = None,
        num_ctx: int | None = None,
    ) -> str:
        started = time.monotonic()
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        content, stats = self._chat(
            messages, model, think=think, on_token=on_token, num_ctx=num_ctx
        )
        if think and not (content or "").strip():
            # A thinking model can spend the whole window on its reasoning and
            # hand back an empty answer — measured on qwen3.5:4b with a
            # long prompt: 493 s, then nothing. Asking again without
            # thinking is the cheap way out; thinking is a bonus, not the task.
            log.warning("%s: empty answer with think=True — asking again without", feature)
            content, second = self._chat(
                messages, model, think=False, on_token=on_token, num_ctx=num_ctx
            )
            if on_token is None:  # a stream was already shown; do not double the totals
                for key in ("prompt_tokens", "output_tokens", "prompt_ms", "generation_ms"):
                    if stats.get(key) is None:
                        stats[key] = second.get(key)
        log_inference(feature, model, int((time.monotonic() - started) * 1000), **stats)
        return content

    def structured(self, feature: str, system: str, user: str, schema: type[T], model: str) -> T:
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        json_schema = schema.model_json_schema()
        started = time.monotonic()
        retries = 0
        content, stats = self._chat(messages, model, format=json_schema)
        try:
            result = schema.model_validate_json(content)
        except ValidationError as first_error:
            retries = 1
            messages += [
                {"role": "assistant", "content": content},
                {
                    "role": "user",
                    "content": f"Your JSON failed validation:\n{first_error}\nReturn corrected JSON only.",
                },
            ]
            content, stats2 = self._chat(messages, model, format=json_schema)
            for key in stats:
                if stats.get(key) is not None or stats2.get(key) is not None:
                    stats[key] = (stats.get(key) or 0) + (stats2.get(key) or 0)
            try:
                result = schema.model_validate_json(content)
            except ValidationError as second_error:
                log_inference(
                    feature, model, int((time.monotonic() - started) * 1000),
                    stats["prompt_tokens"], stats["output_tokens"], retries,
                    prompt_ms=stats["prompt_ms"], generation_ms=stats["generation_ms"],
                )
                raise SchemaValidationFailed(str(second_error)) from second_error
        log_inference(
            feature, model, int((time.monotonic() - started) * 1000),
            stats["prompt_tokens"], stats["output_tokens"], retries,
            prompt_ms=stats["prompt_ms"], generation_ms=stats["generation_ms"],
        )
        return result


class Routed(LlmClient):
    """The client the app actually uses: local, unless the input is big and the
    cloud door is open (llm/openrouter.py explains the three locks).

    On any failure the local model answers instead. A capture that ran into a
    missing network must not be lost — it is only slower, which is where it
    started.
    """

    def __init__(self, local: LlmClient):
        self.local = local
        # True when the last answer came from the cloud — the settings show it.
        self.last_remote = False
        # Called with the provider's reason when a cloud call failed and the
        # local model answered instead. Set by the app: this layer may not talk
        # to the user, but it must not swallow the reason either.
        self.on_remote_error: Callable[[str], None] | None = None
        self._last_reason: str | None = None

    def _remote(self, system: str, user: str) -> LlmClient | None:
        """Decided by the length of the whole prompt: a short question with a
        long meeting transcript in its context is a long input."""
        from guppi.llm import openrouter

        self.last_remote = False
        try:
            return openrouter.client_if_wanted(f"{system}\n{user}")
        except Exception:  # noqa: BLE001 — settings trouble must never break a call
            log.exception("could not decide about the cloud client")
            return None

    def _fallback(self, feature: str, error: Exception) -> None:
        log.warning(
            "OpenRouter failed for %s (%s: %s) — using the local model",
            feature,
            type(error).__name__,
            error,
        )
        reason = str(error) or type(error).__name__
        if reason == self._last_reason:
            # A map-reduce asks eighteen times; one broken key is one problem,
            # not eighteen notices.
            return
        self._last_reason = reason
        callback = self.on_remote_error
        if callback is not None:
            try:
                callback(reason)
            except Exception:  # noqa: BLE001 — a broken notice must not break the answer
                log.exception("could not report the cloud failure")

    def generate(
        self,
        feature: str,
        system: str,
        user: str,
        model: str,
        think: bool = False,
        on_token: Callable[[str], None] | None = None,
        num_ctx: int | None = None,
    ) -> str:
        remote = self._remote(system, user)
        if remote is not None:
            try:
                answer = remote.generate(
                    feature, system, user, model, think=think, on_token=on_token, num_ctx=num_ctx
                )
            except Exception as error:  # noqa: BLE001 — see the class docstring
                self._fallback(feature, error)
            else:
                self.last_remote = True
                self._last_reason = None
                return answer
        return self._local_for(model).generate(
            feature, system, user, model, think=think, on_token=on_token, num_ctx=num_ctx
        )

    def structured(self, feature: str, system: str, user: str, schema: type[T], model: str) -> T:
        remote = self._remote(system, user)
        if remote is not None:
            try:
                answer = remote.structured(feature, system, user, schema, model)
            except Exception as error:  # noqa: BLE001 — see the class docstring
                self._fallback(feature, error)
            else:
                self.last_remote = True
                self._last_reason = None
                return answer
        return self._local_for(model).structured(feature, system, user, schema, model)

    def _local_for(self, model: str) -> LlmClient:
        """Ollama, unless the model is named "colibri/…" (llm/colibri.py).

        No fallback from colibri to Ollama: the user chose that model for this
        job, and another model's answer would pass for its answer. A server that
        is not running fails the call the way a stopped Ollama does.
        """
        from guppi.llm import colibri

        return colibri.client() if colibri.is_colibri(model) else self.local


def default_client() -> LlmClient:
    from guppi.services import settings

    return Routed(
        OllamaClient(settings.get("ollama_base_url") or "http://localhost:11434")
    )
