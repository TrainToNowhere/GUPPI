"""The local engine: colibri's `coli serve`.

colibri runs large mixture-of-experts models on the CPU and RAM this computer
already has — it keeps the active part in memory and reads the experts from the
disk when they are asked for. Measured by the user: Qwen3.6 35B answers at about
16 tokens per second there, where the same model through Ollama on a 4 GB card
took minutes for a meeting page. Ollama is gone since (journal E101).

Its gateway speaks the OpenAI protocol (colibri docs/api.md): /v1/chat/completions
with `response_format`, usage counts, server-sent events, and /v1/models. So this
is the cloud client pointed at a local address — with three differences:

* `enable_thinking` is sent explicitly, off unless a caller asks for it;
* a stream reports its usage only when asked (`stream_options.include_usage`);
* nothing costs money, so no cost is ever logged — unknown, not zero.

A server holds one model. GUPPI names it "colibri/<id>" (the settings of older
installs say so) or by its bare id; with no model set, the one the server has
loaded is used (`served_model`).
"""

from __future__ import annotations

import json
import logging

import requests

from guppi.llm.openrouter import EngineUnreachable, OpenRouterClient, OpenRouterError

log = logging.getLogger(__name__)

PREFIX = "colibri/"
DEFAULT_BASE_URL = "http://127.0.0.1:8000/v1"
# colibri queues requests (one generation at a time) and a big model reads its
# experts from the disk: a meeting page may legitimately take minutes. A server
# that is not running refuses at once, so the connect timeout stays short.
TIMEOUT = (5, 1800)
LIST_TIMEOUT = 2.0
HEALTH_TIMEOUT = 1.0
# colibri enforces a key only when the server was started with COLI_API_KEY; the
# OpenAI clients it is tested with send one anyway.
API_KEY = "local"

# Models whose engine refused `response_format` ("grammars are not supported by
# the qwen36 engine yet", colibri 2026-11). Asked once per model and run of the
# app: an engine that learns grammars is asked again after a restart.
_NO_GRAMMAR: set[str] = set()

SCHEMA_RULE = (
    "\n\nAnswer with one JSON object only — no other text, no code fence. Its fields and their meaning are given"
    " by this JSON schema; answer with the values, not the schema itself:\n"
)


def _idle(base: str) -> bool:
    """Whether colibri serves nobody else right now (`/health`, its scheduler).

    The time to the first token is the prompt phase only when the request is
    admitted at once; colibri serves one request at a time, and another client
    can hold it for minutes (E71: a 19 899-token prompt from another program).
    It does not report a request's queue time, so a busy or unknown state
    leaves the prompt phase unmeasured rather than passing waiting off as
    reading."""
    root = base[: -len("/v1")] if base.endswith("/v1") else base
    try:
        response = requests.get(f"{root}/health", timeout=HEALTH_TIMEOUT)
        scheduler = response.json()["scheduler"]
        return response.status_code == 200 and scheduler["active"] + scheduler["queued"] == 0
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        return False


def _grammar_refused(error: Exception) -> bool:
    """The engine's own refusal of `response_format` — and only that: any other
    bad request (a prompt too long for the context) stays an error."""
    text = str(error)
    return "HTTP 400" in text and "unsupported_parameter" in text and "response_format" in text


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
    measures_phases = True

    def __init__(self, url: str, model: str = ""):
        super().__init__(API_KEY, model or "unset")
        self._base = url
        self.url = f"{url}/chat/completions"

    def for_model(self, model: str) -> "ColibriClient":
        """A client for `model`; an empty one means the model the server holds.
        A server that names none is still loading (or gone): that is "not there
        yet", so the worker keeps the capture instead of sending "unset" and
        failing it on the 404 (capture 154, journal E138)."""
        from guppi.llm import colibri_sleep

        name = model_id(model) or model_id(served_model())
        if not name:
            colibri_sleep.wake()  # asleep after its idle minutes (#1733): this job wakes it
            raise EngineUnreachable("colibri names no model yet — it may still be loading")
        colibri_sleep.note_use()
        return ColibriClient(self._base, name)

    def _read_stream(self, payload: dict, on_token) -> tuple[str, dict]:
        idle = _idle(self._base)
        text, stats = super()._read_stream(payload, on_token)
        if not idle:
            stats["prompt_ms"] = None  # waiting behind someone else is not reading (E71)
        return text, stats

    def _completions(self, payload: dict) -> tuple[str, dict]:
        """Every call is streamed, also where nobody watches: colibri reports
        token counts only, so the two phases are timed from the stream
        (statistics pp/s and tg/s)."""
        return self._read_stream({**payload, "stream": True, "stream_options": {"include_usage": True}}, None)

    def _extra(self, stream: bool, think: bool) -> dict:
        extra: dict = {"enable_thinking": think}
        if stream:
            extra["stream_options"] = {"include_usage": True}
        return extra

    def label(self) -> str:
        return f"{PREFIX}{self._model}"

    def generate(self, feature, system, user, model, think=False, on_token=None) -> str:
        # The context window is colibri's own, set when the server starts.
        target = self.for_model(model)
        return OpenRouterClient.generate(target, feature, system, user, model, think=think, on_token=on_token)

    def structured(self, feature, system, user, schema, model):
        """With the schema as a grammar where the engine enforces one; where it
        refuses, with the schema in the prompt and the same validation and
        single repair round as every other answer."""
        target = self.for_model(model)
        if target._model not in _NO_GRAMMAR:
            try:
                return OpenRouterClient.structured(target, feature, system, user, schema, model)
            except OpenRouterError as error:
                if not _grammar_refused(error):
                    raise
                _NO_GRAMMAR.add(target._model)
                log.info("colibri: %s enforces no response_format — the schema goes into the prompt", target._model)
        target.send_schema = False
        rule = SCHEMA_RULE + json.dumps(schema.model_json_schema(), ensure_ascii=False)
        return OpenRouterClient.structured(target, feature, system + rule, user, schema, model)

    def _json_of(self, content: str) -> str:
        """Without a grammar a model may wrap its JSON in a code fence or a
        sentence; the object itself is what gets validated."""
        text = (content or "").strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
            text = text.rsplit("```", 1)[0].strip()
        if not text.startswith(("{", "[")):
            start, end = text.find("{"), text.rfind("}")
            if 0 <= start < end:
                text = text[start:end + 1]
        return unwrapped(reopened(repaired_quotes(text)))


# What a JSON schema has at its top. An answer made only of these keys is the
# schema's shape with the values put under "properties".
_SCHEMA_KEYS = frozenset({"description", "properties", "title", "type", "required", "$defs", "additionalProperties"})


def unwrapped(text: str) -> str:
    """The values of an answer written in the shape of its schema.

    Shown the schema, qwen36 answered {"description": …, "properties": {the
    values}}; the validation ignored both keys and every field fell back to
    its default — the Ask path lost its keywords in 24 of 40 questions without
    a word (E83). No schema of the app has a field "properties".
    """
    try:
        data = json.loads(text)
    except ValueError:
        return text
    if (
        isinstance(data, dict)
        and isinstance(data.get("properties"), dict)
        and set(data) <= _SCHEMA_KEYS
    ):
        return json.dumps(data["properties"], ensure_ascii=False)
    return text


def repaired_quotes(text: str) -> str:
    """The JSON with the quotes a model copied into a string escaped.

    Without a grammar qwen36 copies the user's quotes as they are: 'zeigt
    "Meeting-Aufnahme", was …' ended the string early, and the repair round
    wrote it the same way (a capture failed three times, 2026-11-26). Only JSON
    that does not parse is touched, and only if the result parses; anything
    else goes to the repair round unchanged.
    """
    try:
        json.loads(text)
        return text
    except ValueError:
        pass
    out: list[str] = []
    inside = False
    index = 0
    while index < len(text):
        char = text[index]
        if inside and char == "\\":
            out.append(text[index:index + 2])
            index += 2
            continue
        if char == '"':
            if not inside:
                inside = True
            elif _closes(text, index + 1):
                inside = False
            else:
                char = '\\"'
        out.append(char)
        index += 1
    repaired = "".join(out)
    try:
        json.loads(repaired)
    except ValueError:
        return text
    return repaired


def reopened(text: str) -> str:
    """The JSON with a root object closed too early opened again.

    qwen3-coder-30b closed the root after its list: '{"items": […]},
    "changes_existing": false, …}' — and the repair round wrote the same bytes
    (2026-11-27). Only an object followed by a comma and a key is touched, and
    only if the joined text parses as one object.
    """
    try:
        json.loads(text)
        return text
    except ValueError:
        pass
    try:
        _, end = json.JSONDecoder().raw_decode(text)
    except ValueError:
        return text
    head, rest = text[:end], text[end:].lstrip()
    if not head.endswith("}") or not rest.startswith(",") or not rest[1:].lstrip().startswith('"'):
        return text
    joined = head[:-1] + rest
    try:
        return joined if isinstance(json.loads(joined), dict) else text
    except ValueError:
        return text


_LITERALS = ("true", "false", "null")


def _closes(text: str, index: int) -> bool:
    """Whether a quote ending before `index` closes its string: what follows
    must be JSON — a colon, a bracket, or a comma and the next value. ", was"
    is the sentence going on."""
    rest = text[index:].lstrip()
    if not rest or rest[0] in ":}]":
        return True
    if rest[0] != ",":
        return False
    after = rest[1:].lstrip()
    if not after or after[0] in '"{[-0123456789':
        return True
    return any(
        after.startswith(word) and not after[len(word):len(word) + 1].isalpha() for word in _LITERALS
    )


def client() -> ColibriClient:
    return ColibriClient(base_url())


def served_model() -> str:
    """The model the running server holds ("colibri/<id>"), or "" when none answers."""
    models = list_models()
    return models[0] if models else ""


def list_models() -> list[str]:
    """The models the running server offers, prefixed — or [] when it is off or not running."""
    try:
        return [f"{PREFIX}{entry['id']}" for entry in _served() if entry.get("id")]
    except (KeyError, TypeError, AttributeError):
        return []


def served_context() -> int | None:
    """The context window the running server holds (its `context_length`), or
    None when it names none or does not answer. colibri sets it when it starts,
    per model: qwen3.6 65536, qwen3-coder-30b 16384 (2026-11-27)."""
    try:
        windows = [int(entry["context_length"]) for entry in _served() if entry.get("context_length")]
    except (KeyError, TypeError, ValueError, AttributeError):
        return None
    return min(windows) if windows else None


def _served() -> list[dict]:
    """The server's /models entries — [] when it is off or not running."""
    url = base_url()
    if not url:
        return []
    try:
        response = requests.get(f"{url}/models", timeout=LIST_TIMEOUT)
        if response.status_code != 200:
            return []
        return list(response.json().get("data") or [])
    except (requests.RequestException, ValueError, TypeError, AttributeError):
        return []
