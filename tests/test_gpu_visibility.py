"""Where the local model is actually running.

A local model that does not fit the graphics card runs partly on the CPU, and
that is the whole explanation of a slow answer. Ollama reports it per loaded
model (`/api/ps` carries size and size_vram), so the app can say it instead of
leaving the user guessing — in the inference dashboard, next to the model
fields, and in `make doctor`.
"""

from __future__ import annotations

import json
import urllib.error

import pytest

from mindunload.llm import client as llm_client
from mindunload.services import ollama_check
from mindunload.services import settings as settings_service

PS = {
    "models": [
        {
            "name": "phi4-mini:latest",
            "size": 2_875_433_237,
            "size_vram": 2_692_124_507,
            "context_length": 2048,
        },
        {
            "name": "qwen3.5:4b",
            "size": 3_900_000_000,
            "size_vram": 2_200_000_000,
            "context_length": 8192,
        },
    ]
}


# --- what Ollama says about a loaded model ---------------------------------


@pytest.fixture
def ps(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(PS).encode()

    monkeypatch.setattr(ollama_check.urllib.request, "urlopen", lambda url, timeout: Response())
    return PS


def test_the_loaded_models_carry_their_vram_share(ps):
    models = ollama_check.loaded("http://x")

    assert [m.name for m in models] == ["phi4-mini:latest", "qwen3.5:4b"]
    assert models[0].gpu_share == pytest.approx(0.94, abs=0.01)
    assert models[0].on_cpu is False  # 94 % is "on the GPU"
    assert models[1].gpu_share == pytest.approx(0.56, abs=0.01)
    assert models[1].on_cpu is True


def test_nothing_loaded_is_an_empty_list_not_an_error(monkeypatch):
    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b'{"models": []}'

    monkeypatch.setattr(ollama_check.urllib.request, "urlopen", lambda url, timeout: Response())

    assert ollama_check.loaded("http://x") == []


def test_an_unreachable_ollama_reports_no_loaded_models(monkeypatch):
    def boom(url, timeout):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(ollama_check.urllib.request, "urlopen", boom)

    assert ollama_check.loaded("http://x") == []


# --- the card -------------------------------------------------------------


def test_the_gpu_is_read_from_nvidia_smi(monkeypatch):
    monkeypatch.setattr(ollama_check.shutil, "which", lambda name: "/usr/bin/nvidia-smi")

    class Done:
        returncode = 0
        stdout = "NVIDIA RTX 500 Ada Generation Laptop GPU, 4094\n"

    monkeypatch.setattr(ollama_check.subprocess, "run", lambda *a, **k: Done())

    name, vram = ollama_check.gpu()

    assert "RTX 500" in name
    assert vram == 4094 * 1024 * 1024


def test_without_nvidia_smi_there_is_no_card(monkeypatch):
    monkeypatch.setattr(ollama_check.shutil, "which", lambda name: None)

    assert ollama_check.gpu() is None


def test_a_broken_nvidia_smi_is_not_an_error(monkeypatch):
    monkeypatch.setattr(ollama_check.shutil, "which", lambda name: "/usr/bin/nvidia-smi")

    def boom(*args, **kwargs):
        raise OSError("no such device")

    monkeypatch.setattr(ollama_check.subprocess, "run", boom)

    assert ollama_check.gpu() is None


# --- the one knob the app has --------------------------------------------


def test_the_context_window_can_be_traded_for_vram():
    """Measured: phi4-mini reaches 73 % GPU at 8192 and 94 % at 2048."""
    settings_service.set("num_ctx", "2048")

    assert llm_client.default_num_ctx() == 2048


def test_the_default_window_is_used_when_nothing_is_set():
    assert llm_client.default_num_ctx() == llm_client.DEFAULT_NUM_CTX


def test_a_nonsense_window_falls_back_instead_of_breaking_inference():
    settings_service.set("num_ctx", "viel")

    assert llm_client.default_num_ctx() == llm_client.DEFAULT_NUM_CTX


def test_a_meeting_still_gets_the_room_it_needs():
    """The floor is the configured window, the ceiling is the transcript."""
    from mindunload.pipeline import meeting_num_ctx

    settings_service.set("num_ctx", "2048")

    assert meeting_num_ctx("kurz") >= 2048
    assert meeting_num_ctx("x" * 60_000) > 2048
