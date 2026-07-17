"""Startup check: is Ollama reachable, are the configured models pulled?

Uses stdlib urllib so the check works even before optional deps are present,
and returns a structured result the UI turns into a banner with instructions.
Also lists the installed models so the settings screen can offer them instead
of asking the user to type model names correctly.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class OllamaStatus:
    reachable: bool
    missing_models: list[str] = field(default_factory=list)
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.reachable and not self.missing_models


def _model_name(entry: dict) -> str:
    """/api/tags carries both keys; older builds only "name"."""
    return entry.get("name") or entry.get("model") or ""


def _tags(base_url: str, timeout: float) -> dict:
    url = base_url.rstrip("/") + "/api/tags"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.load(resp)


def list_models(base_url: str, timeout: float = 3.0) -> list[str]:
    """Installed models usable for chat, sorted by name.

    /api/tags reports capabilities, so embedding-only models are filtered out
    here rather than being offered as a model the app would fail on. Returns []
    when Ollama is unreachable — the caller keeps its configured value.
    """
    try:
        data = _tags(base_url, timeout)
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError) as e:
        log.info("listing ollama models failed: %s", e)
        return []
    names = []
    for entry in data.get("models", []):
        capabilities = entry.get("capabilities")
        # Older builds omit capabilities entirely — then don't filter anything out.
        if capabilities is None or "completion" in capabilities:
            names.append(_model_name(entry))
    return sorted(name for name in names if name)


def check(base_url: str, required_models: list[str], timeout: float = 3.0) -> OllamaStatus:
    try:
        data = _tags(base_url, timeout)
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError) as e:
        return OllamaStatus(reachable=False, missing_models=list(required_models), error=str(e))

    installed = {_model_name(m) for m in data.get("models", [])}
    # "qwen3:8b" should also match an installed "qwen3:8b-q4_K_M" style tag base
    installed_bases = {name.split(":")[0] for name in installed}

    missing = []
    for model in required_models:
        if model in installed:
            continue
        if ":" not in model and model in installed_bases:
            continue
        missing.append(model)
    return OllamaStatus(reachable=True, missing_models=missing)
