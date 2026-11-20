"""The local API has no login, so it must not answer a foreign page or host."""

from __future__ import annotations

from fastapi.testclient import TestClient
import pytest

from guppi.services import atlassian_sync, ollama_check, settings as settings_service, voice
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(
        ollama_check, "check", lambda url, models: ollama_check.OllamaStatus(reachable=True)
    )
    monkeypatch.setattr(ollama_check, "list_models", lambda *a, **k: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "[::1]:8765", "testserver"])
def test_local_hosts_are_served(client, host):
    assert client.get("/api/health", headers={"Host": host}).status_code == 200


def test_a_foreign_host_is_refused(client):
    # DNS rebinding: the attacker's name resolves to 127.0.0.1
    response = client.get("/api/health", headers={"Host": "evil.example:8765"})
    assert response.status_code == 403


def test_a_foreign_origin_cannot_change_anything(client):
    response = client.post(
        "/api/items",
        json={"type": "TASK", "title": "x"},
        headers={"Origin": "https://evil.example"},
    )
    assert response.status_code == 403


def test_a_local_origin_may_change_things(client):
    response = client.post(
        "/api/items",
        json={"type": "TASK", "title": "x"},
        headers={"Origin": "http://127.0.0.1:8765"},
    )
    assert response.status_code == 200


def test_reads_with_a_foreign_origin_are_not_blocked_by_the_guard(client):
    # reads are protected by the browser's same-origin policy, not by this guard
    response = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert response.status_code == 200


def test_import_demands_a_json_content_type(client):
    body = '{"items": []}'
    plain = client.post("/api/import", content=body, headers={"Content-Type": "text/plain"})
    assert plain.status_code == 415
    ok = client.post("/api/import", content=body, headers={"Content-Type": "application/json"})
    assert ok.status_code == 200


def test_secrets_are_never_sent_back(client):
    for key in ("openrouter_api_key", "atlassian_token", "mail_sync_password", "mail_sync_secret"):
        settings_service.set(key, "TOPSECRET")
    response = client.get("/api/settings")
    assert "TOPSECRET" not in response.text
    fields = {f["key"]: f for g in response.json()["groups"] for f in g["fields"]}
    for key in ("openrouter_api_key", "atlassian_token", "mail_sync_password", "mail_sync_secret"):
        assert fields[key]["value"] == ""
        assert fields[key]["is_set"] is True
    settings_service.set("openrouter_api_key", "")
    fields = {
        f["key"]: f for g in client.get("/api/settings").json()["groups"] for f in g["fields"]
    }
    assert fields["openrouter_api_key"]["is_set"] is False


def test_an_empty_password_patch_keeps_the_stored_value(client):
    settings_service.set("atlassian_token", "keep-me")
    client.patch("/api/settings", json={"key": "atlassian_token", "value": ""})
    assert settings_service.get("atlassian_token") == "keep-me"
    client.patch("/api/settings", json={"key": "atlassian_token", "value": "new"})
    assert settings_service.get("atlassian_token") == "new"


def test_the_cloud_test_falls_back_to_the_stored_key_for_an_empty_one(client, monkeypatch):
    settings_service.set("openrouter_api_key", "stored-key")
    settings_service.set("openrouter_model", "some/model")
    seen = []

    class Fake:
        def __init__(self, key, model):
            seen.append(key)

        def generate(self, *args):
            return "OK"

    from guppi.llm import openrouter

    monkeypatch.setattr(openrouter, "OpenRouterClient", Fake)
    result = client.post("/api/openrouter/test", json={"key": ""}).json()
    assert result["ok"] is True
    assert seen == ["stored-key"]


def test_the_atlassian_site_must_be_https(client):
    refused = client.patch("/api/settings", json={"key": "atlassian_url", "value": "http://x.atlassian.net"})
    assert refused.status_code == 400
    assert settings_service.get("atlassian_url") in (None, "")
    ok = client.patch("/api/settings", json={"key": "atlassian_url", "value": "https://x.atlassian.net"})
    assert ok.status_code == 200


def test_a_stored_http_site_is_not_used_for_the_basic_auth_login():
    settings_service.set("atlassian_url", "http://x.atlassian.net")
    settings_service.set("atlassian_email", "a@b.c")
    settings_service.set("atlassian_token", "t")
    assert atlassian_sync.config().is_complete is False
