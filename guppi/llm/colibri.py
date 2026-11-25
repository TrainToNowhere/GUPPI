"""A second engine on this machine: colibri's `coli serve`.

colibri runs large mixture-of-experts models on the CPU and RAM this computer
already has — it keeps the active part in memory and reads the experts from the
disk when they are asked for. Measured by the user: Qwen3.6 35B answers at about
16 tokens per second there, where the same model through Ollama on a 4 GB card
took minutes for a meeting page.

Its gateway speaks the OpenAI protocol (colibri docs/api.md): /v1/chat/completions
with `response_format`, usage counts, server-sent events, and /v1/models. So this
is the cloud client pointed at a local address — with three differences:

* `enable_thinking` is sent explicitly, off unless a caller asks for it — the
  same rule as for Ollama (llm/client.py);
* a stream reports its usage only when asked (`stream_options.include_usage`);
* nothing costs money, so no cost is ever logged — unknown, not zero.

Which model goes where is the model's name: "colibri/<id>" is colibri, anything
else stays with Ollama. A user can therefore mix — a small model on the graphics
card for the quick calls, a big one through colibri for the meeting pages. An
empty address switches colibri off; then nothing is ever asked.
"""

from __future__ import annotations

import logging

import requests

from guppi.llm.openrouter import OpenRouterClient

log = logging.getLogger(__name__)

PREFIX = "colibri/"
DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"
# colibri queues requests (one generation at a time) and a big model reads its
# experts from the disk: a meeting page may legitimately take minutes. A server
# that is not running refuses at once, so the connect timeout stays short.
TIMEOUT = (5, 1800)
LIST_TIMEOUT = 2.0
# colibri enforces a key only when the server was started with COLI_API_KEY; the
# OpenAI clients it is tested with send one anyway.
API_KEY = "local"


def is_colibri(model: str) -> bool:
    return (model or "").startswith(PREFIX)


def model_id(model: str) -> str:
    """The id the server knows ("qwen36-35b") from GUPPI's name ("colibri/qwen36-35b")."""
    return model[len(PREFIX):] if is_colibri(model) else model


def base_url() -> str:
    from guppi.services import settings

    value = settings.get("colibri_base_url")
    return (DEFAULT_BASE_URL if value is None else value).strip().rstrip("/")


class ColibriClient(OpenRouterClient):
    """The OpenAI-compatible client, aimed at `coli serve`. The model comes per call."""

    timeout = TIMEOUT

    def __init__(self, url: str, model: str = ""):
        super().__init__(API_KEY, model or "unset")
        self._base = url
        self.url = f"{url}/chat/completions"

    def for_model(self, model: str) -> "ColibriClient":
        return ColibriClient(self._base, model_id(model))

    def _extra(self, stream: bool, think: bool) -> dict:
        extra: dict = {"enable_thinking": think}
        if stream:
            extra["stream_options"] = {"include_usage": True}
        return extra

    def label(self) -> str:
        return f"{PREFIX}{self._model}"

    def generate(self, feature, system, user, model, think=False, on_token=None, num_ctx=None) -> str:
        # num_ctx is Ollama's knob; colibri's context is set when the server starts.
        target = self.for_model(model)
        return OpenRouterClient.generate(target, feature, system, user, model, think=think, on_token=on_token)

    def structured(self, feature, system, user, schema, model):
        return OpenRouterClient.structured(self.for_model(model), feature, system, user, schema, model)


def client() -> ColibriClient:
    return ColibriClient(base_url())


def list_models() -> list[str]:
    """The models the running server offers, prefixed — or [] when it is off or not running."""
    url = base_url()
    if not url:
        return []
    try:
        response = requests.get(f"{url}/models", timeout=LIST_TIMEOUT)
        if response.status_code != 200:
            return []
        return [f"{PREFIX}{entry['id']}" for entry in response.json().get("data") or [] if entry.get("id")]
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return []
