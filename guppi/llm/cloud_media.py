"""The phone's ears, eyes and memory through the cloud (task 1636).

On the phone there is no whisper, no OCR model and no embedding model: the user decided on 2026-12-04 that every model
function there runs through the API. Three calls to OpenRouter, each with the stored key:

* `transcribe` — a recording to text (POST /audio/transcriptions),
* `read_image` — the text on a picture, read by the chat model the settings name (it takes images),
* `embed` — passages to vectors (POST /embeddings), for entries made after the switch-on only
  (services/embeddings.py keeps that line).

Each call lands in the inference log like a chat answer, so the dashboard shows what left the phone.
"""

from __future__ import annotations

import base64
import logging
import time
from pathlib import Path

import requests

from guppi.llm.client import log_inference
from guppi.llm.openrouter import OpenRouterError, _cost, _request_failed, _status_failed

log = logging.getLogger(__name__)

API = "https://openrouter.ai/api/v1"
TIMEOUT = (15, 300)
# A question waits for its own embedding: on a network that hangs, the words answer after half a minute instead.
EMBED_TIMEOUT = (10, 30)
# The cheapest of OpenRouter's speech models that knows German well (whisper-large-v3-turbo, 2026-12-04).
STT_MODEL = "openai/whisper-large-v3-turbo"
# Same family as the desktop's local embedder (Qwen3-Embedding), so the query prefix means the same.
EMBEDDING_MODEL = "qwen/qwen3-embedding-4b"
# What the transcription endpoint accepts, by file suffix.
AUDIO_FORMATS = {".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "m4a", ".ogg": "ogg", ".webm": "webm",
                 ".aac": "aac"}
READ_PROMPT = (
    "Write down all text visible in this picture, exactly as written, line by line, top to bottom. "
    "Keep tables as rows. Output only the text, no comment. If there is no text, output nothing."
)


def _key() -> str:
    from guppi.services import settings

    key = (settings.get("openrouter_api_key") or "").strip()
    if not key:
        raise OpenRouterError("no API key")
    return key


def _setting(name: str, default: str) -> str:
    from guppi.services import settings

    return (settings.get(name) or "").strip() or default


def _post(path: str, payload: dict, timeout=TIMEOUT) -> dict:
    try:
        response = requests.post(f"{API}/{path}", json=payload, timeout=timeout,
                                 headers={"Authorization": f"Bearer {_key()}", "Content-Type": "application/json"})
    except requests.RequestException as error:
        raise _request_failed(error) from error
    if response.status_code != 200:
        raise _status_failed(response)
    try:
        return response.json()
    except ValueError as error:
        raise OpenRouterError(f"unreadable answer: {error}") from error


def _log(feature: str, model: str, started: float, usage: dict) -> None:
    log_inference(feature, model, int((time.monotonic() - started) * 1000),
                  usage.get("prompt_tokens") or usage.get("input_tokens"), usage.get("completion_tokens"),
                  cost_usd=_cost(usage))


def transcribe(path: str, language: str | None) -> tuple[str, float]:
    """A recording as text, and how long it was in seconds (0 when the answer does not say)."""
    audio_format = AUDIO_FORMATS.get(Path(path).suffix.lower())
    if audio_format is None:
        raise OpenRouterError(f"no transcription for {Path(path).suffix or 'files without a suffix'}")
    model = _setting("openrouter_stt_model", STT_MODEL)
    payload: dict = {"model": model,
                     "input_audio": {"data": base64.b64encode(Path(path).read_bytes()).decode("ascii"),
                                     "format": audio_format}}
    if language and language != "auto":
        payload["language"] = language
    started = time.monotonic()
    body = _post("audio/transcriptions", payload)
    usage = body.get("usage") or {}
    _log("transcription", model, started, usage)
    seconds = usage.get("seconds")
    return str(body.get("text") or "").strip(), float(seconds) if isinstance(seconds, (int, float)) else 0.0


def _image_type(data: bytes) -> str:
    if data.startswith(b"\x89PNG"):
        return "image/png"
    if data.startswith(b"\xff\xd8"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    raise OpenRouterError("not a picture the model can read")


def read_image(data: bytes) -> str:
    """The text on a picture, read by the chat model the settings name."""
    from guppi.llm.openrouter import settings_state

    _, _, model, _ = settings_state()
    if not model:
        raise OpenRouterError("no model chosen")
    url = f"data:{_image_type(data)};base64,{base64.b64encode(data).decode('ascii')}"
    payload = {"model": model, "temperature": 0, "messages": [{"role": "user", "content": [
        {"type": "text", "text": READ_PROMPT},
        {"type": "image_url", "image_url": {"url": url}},
    ]}]}
    started = time.monotonic()
    body = _post("chat/completions", payload)
    try:
        content = body["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as error:
        raise OpenRouterError("no answer in the response") from error
    # Some providers answer in parts ([{"type": "text", "text": …}]) rather than one string.
    text = content if isinstance(content, str) else "".join(
        part.get("text") or "" for part in content if isinstance(part, dict))
    _log("image_text", model, started, body.get("usage") or {})
    return text.strip()


class CloudEmbedder:
    """The embedder's interface (`embed(texts)` → normalised rows) over the API."""

    batch = 32

    def __init__(self, model: str | None = None):
        self.model = model or _setting("openrouter_embedding_model", EMBEDDING_MODEL)
        self.name = self.model  # the vector index notes which model built it

    def embed(self, texts: list[str]):
        import numpy as np

        if not texts:
            return np.zeros((0, 0), dtype=np.float32)
        rows: list[list[float]] = []
        for start in range(0, len(texts), self.batch):
            began = time.monotonic()
            body = _post("embeddings", {"model": self.model, "input": texts[start:start + self.batch]},
                         timeout=EMBED_TIMEOUT)
            try:
                data = sorted(body["data"], key=lambda row: row.get("index", 0))
                rows.extend(row["embedding"] for row in data)
            except (KeyError, TypeError) as error:
                raise OpenRouterError("no vectors in the response") from error
            _log("embedding", self.model, began, body.get("usage") or {})
        if len(rows) != len(texts):
            raise OpenRouterError(f"{len(rows)} vectors for {len(texts)} passages")
        vectors = np.asarray(rows, dtype=np.float32)
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
