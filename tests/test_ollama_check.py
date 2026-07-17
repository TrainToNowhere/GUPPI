"""Model discovery for the settings screen and the startup banner."""

import json
import urllib.error

import pytest

from workplanner.services import ollama_check

TAGS = {
    "models": [
        {"name": "qwen3:4b", "model": "qwen3:4b", "capabilities": ["completion", "tools", "thinking"]},
        {"name": "gemma3:4b", "model": "gemma3:4b", "capabilities": ["completion", "vision"]},
        {"name": "nomic-embed-text", "model": "nomic-embed-text", "capabilities": ["embedding"]},
        {"name": "qwen3:8b", "model": "qwen3:8b", "capabilities": ["completion"]},
    ]
}


@pytest.fixture
def tags(monkeypatch):
    def fake(base_url, timeout):
        return TAGS

    monkeypatch.setattr(ollama_check, "_tags", fake)


def test_lists_only_chat_capable_models_sorted(tags):
    # An embedding model must never be offered as a chat model.
    assert ollama_check.list_models("http://x") == ["gemma3:4b", "qwen3:4b", "qwen3:8b"]


def test_unreachable_ollama_lists_nothing_instead_of_raising(monkeypatch):
    def boom(base_url, timeout):
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(ollama_check, "_tags", boom)
    assert ollama_check.list_models("http://x") == []


def test_models_without_capabilities_are_kept(monkeypatch):
    """Older Ollama builds report no capabilities — filtering would hide everything."""
    monkeypatch.setattr(ollama_check, "_tags", lambda base_url, timeout: {"models": [{"name": "old:7b"}]})
    assert ollama_check.list_models("http://x") == ["old:7b"]


def test_entry_without_name_falls_back_to_model_key(monkeypatch):
    monkeypatch.setattr(ollama_check, "_tags", lambda b, t: {"models": [{"model": "only-model-key:1b"}]})
    assert ollama_check.list_models("http://x") == ["only-model-key:1b"]


def test_check_reports_missing_models(tags):
    status = ollama_check.check("http://x", ["qwen3:8b", "qwen3:14b"])
    assert status.reachable is True
    assert status.missing_models == ["qwen3:14b"]
    assert status.ok is False


def test_check_is_ok_when_everything_is_pulled(tags):
    assert ollama_check.check("http://x", ["qwen3:8b", "qwen3:4b"]).ok is True
