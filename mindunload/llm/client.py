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

import time
from abc import ABC, abstractmethod
from typing import Callable, TypeVar

from pydantic import BaseModel, ValidationError

from mindunload.db.engine import session
from mindunload.db.models import InferenceLog

T = TypeVar("T", bound=BaseModel)

DEFAULT_NUM_CTX = 8192
STRUCTURED_OPTIONS = {"temperature": 0, "num_ctx": DEFAULT_NUM_CTX}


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
            )
        )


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
            options=STRUCTURED_OPTIONS if format else {"num_ctx": num_ctx or DEFAULT_NUM_CTX},
            **extra,
        )
        stats = {
            "prompt_tokens": response.get("prompt_eval_count"),
            "output_tokens": response.get("eval_count"),
        }
        return response["message"]["content"], stats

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
        stats = {"prompt_tokens": None, "output_tokens": None}
        for chunk in self._client.chat(
            model=model,
            messages=messages,
            options={"num_ctx": num_ctx or DEFAULT_NUM_CTX},
            stream=True,
            **extra,
        ):
            piece = chunk["message"]["content"] or ""
            if piece:
                parts.append(piece)
                on_token(piece)
            if chunk.get("done"):
                stats = {
                    "prompt_tokens": chunk.get("prompt_eval_count"),
                    "output_tokens": chunk.get("eval_count"),
                }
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
        content, stats = self._chat(
            [{"role": "system", "content": system}, {"role": "user", "content": user}],
            model,
            think=think,
            on_token=on_token,
            num_ctx=num_ctx,
        )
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
                )
                raise SchemaValidationFailed(str(second_error)) from second_error
        log_inference(
            feature, model, int((time.monotonic() - started) * 1000),
            stats["prompt_tokens"], stats["output_tokens"], retries,
        )
        return result


def default_client() -> LlmClient:
    from mindunload.services import settings

    return OllamaClient(settings.get("ollama_base_url") or "http://localhost:11434")
