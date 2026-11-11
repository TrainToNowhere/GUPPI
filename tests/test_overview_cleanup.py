"""Briefing, day plan and the separate resurfacing block are gone."""

from __future__ import annotations

import importlib.util

from fastapi.testclient import TestClient
import pytest

from guppi.services import ollama_check, voice
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(ollama_check, "check", lambda url, models: ollama_check.OllamaStatus(reachable=True))
    monkeypatch.setattr(ollama_check, "list_models", lambda *a, **k: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


def test_the_briefing_endpoint_is_gone(client):
    assert client.post("/api/today/briefing").status_code in (404, 405)


def test_the_module_behind_briefing_and_day_plan_is_gone():
    assert importlib.util.find_spec("guppi.services.assist") is None


def test_the_overview_no_longer_carries_a_briefing(client):
    assert "briefing" not in client.get("/api/today").json()


def test_the_settings_have_no_briefing_time(client):
    assert "briefing_time" not in client.get("/api/settings").text


def test_the_day_plan_endpoint_is_gone(client):
    assert client.post("/api/today/plan").status_code in (404, 405)


def test_the_overview_no_longer_carries_a_plan(client):
    assert "plan" not in client.get("/api/today").json()
