"""LLM provider abstraction (§5): a thin interface, colibri on this machine.

The local engine is colibri (llm/colibri.py); Ollama was removed on the user's
decision (2026-11-26, journal E101). structured() validates every answer with
pydantic and allows exactly ONE repair retry that feeds the validation error
back to the model. Every call is written to inference_log (lesson learned #9).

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
    ) -> str:
        """Free-text completion. think=True only for rare quality tasks (§4).

        With on_token the answer is streamed: every chunk is handed over as it
        arrives AND the full text is still returned, so callers that ignore the
        stream behave exactly as before.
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


class Routed(LlmClient):
    """The client the app actually uses: local, unless the input is big and the
    cloud door is open (llm/openrouter.py explains the three locks).

    On any failure the local model answers instead. A capture that ran into a
    missing network must not be lost — it is only slower, which is where it
    started.
    """

    def __init__(self, local: LlmClient | None = None):
        # None: colibri at the address the settings name, read at every call so
        # a changed address counts at once. Tests pass a fake.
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
    ) -> str:
        remote = self._remote(system, user)
        if remote is not None:
            try:
                answer = remote.generate(feature, system, user, model, think=think, on_token=on_token)
            except Exception as error:  # noqa: BLE001 — see the class docstring
                self._fallback(feature, error)
            else:
                self.last_remote = True
                self._last_reason = None
                return answer
        return self._local().generate(feature, system, user, model, think=think, on_token=on_token)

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
        return self._local().structured(feature, system, user, schema, model)

    def _local(self) -> LlmClient:
        """colibri (llm/colibri.py). A server that is not running fails the call;
        the worker keeps the capture waiting for it (worker.EngineWaiting)."""
        if self.local is not None:
            return self.local
        from guppi import device

        if device.on_android():
            return NoLocalModel()
        from guppi.llm import colibri

        return colibri.client()


def default_client() -> LlmClient:
    return Routed()


class NoLocalModel:
    """The phone has no local model (E169): a call that did not go to the cloud waits for one, with the reason."""

    REASON = "no Cloud model on this phone yet — Settings → Cloud: API key and model"

    def generate(self, feature, system, user, model, think=False, on_token=None) -> str:
        from guppi.llm.openrouter import EngineUnreachable

        raise EngineUnreachable(self.REASON)

    def structured(self, feature, system, user, schema, model):
        from guppi.llm.openrouter import EngineUnreachable

        raise EngineUnreachable(self.REASON)
