"""What Ollama is doing here: reachable, pulled, and on which processor.

Uses stdlib urllib so the check works even before optional deps are present,
and returns a structured result the UI turns into a banner with instructions.
Also lists the installed models — and their sizes — so the settings screen can
offer them instead of asking the user to type model names correctly.

The last question is the one people ask when a local model feels slow: *is it
running on the GPU?* Ollama answers it per loaded model (`/api/ps` carries
`size` and `size_vram`), which is why the dashboard can show the split instead
of guessing. A 4 GB card and a 3.4 GB model leave nothing for the context, and
the share that ends up on the CPU is exactly what makes an answer crawl.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
import shutil
import subprocess
from dataclasses import dataclass, field

log = logging.getLogger(__name__)


@dataclass
class LoadedModel:
    """One model Ollama currently holds in memory, and where that memory is."""

    name: str
    size: int
    size_vram: int
    context: int | None = None

    @property
    def gpu_share(self) -> float:
        """0..1 — the part of the model that sits in VRAM. 1.0 is all GPU."""
        return self.size_vram / self.size if self.size else 0.0

    @property
    def on_cpu(self) -> bool:
        """Is this worth a warning?

        Ollama itself prints "100% GPU" when everything fits; a few percent on
        the CPU is normally the KV cache and costs little. Below nine tenths the
        model is visibly split, and that is the number that explains a slow
        answer — so that is where the app says something.
        """
        return self.gpu_share < 0.9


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


def model_sizes(base_url: str, timeout: float = 3.0) -> dict[str, int]:
    """Installed models with their size in bytes — for "does this fit the GPU?"."""
    try:
        data = _tags(base_url, timeout)
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError) as e:
        log.info("listing ollama model sizes failed: %s", e)
        return {}
    sizes = {}
    for entry in data.get("models", []):
        name = _model_name(entry)
        size = entry.get("size")
        if name and isinstance(size, int):
            sizes[name] = size
    return sizes


def loaded(base_url: str, timeout: float = 2.0) -> list[LoadedModel]:
    """Models Ollama has in memory right now, with their VRAM share.

    Empty is the normal case: Ollama unloads a model a few minutes after the
    last request, so a dashboard opened later sees nothing — that is not an
    error, it is an idle machine.
    """
    url = base_url.rstrip("/") + "/api/ps"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            data = json.load(resp)
    except (urllib.error.URLError, OSError, json.JSONDecodeError, TimeoutError) as e:
        log.info("querying ollama's loaded models failed: %s", e)
        return []
    models = []
    for entry in data.get("models", []):
        name = _model_name(entry)
        if not name:
            continue
        models.append(
            LoadedModel(
                name=name,
                size=int(entry.get("size") or 0),
                size_vram=int(entry.get("size_vram") or 0),
                context=entry.get("context_length"),
            )
        )
    return models


def gpu() -> tuple[str, int] | None:
    """The GPU Ollama can use and its VRAM in bytes, or None if there is none.

    Read from nvidia-smi because neither Ollama's API nor Python knows the
    card: Ollama reports what it *put* in VRAM, never how much there is.
    """
    binary = shutil.which("nvidia-smi")
    if binary is None:
        return None
    try:
        out = subprocess.run(
            [binary, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=2,
        )
    except (OSError, subprocess.SubprocessError) as e:
        log.info("nvidia-smi failed: %s", e)
        return None
    first = (out.stdout or "").strip().splitlines()
    if out.returncode != 0 or not first:
        return None
    name, _, mib = first[0].rpartition(",")
    try:
        return name.strip(), int(float(mib.strip())) * 1024 * 1024
    except ValueError:
        return None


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
