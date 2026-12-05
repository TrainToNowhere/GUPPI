"""The local API has no login, so it must not answer a foreign page or host."""

from __future__ import annotations

import inspect

from fastapi.testclient import TestClient
import pytest

from guppi.services import atlassian_sync, settings as settings_service, voice
from guppi.llm import colibri
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(colibri, "list_models", lambda: [])  # no server asked from a test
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


def test_origin_null_cannot_change_anything(client):
    # sandboxed iframes and redirects send the literal string "null"
    response = client.post("/api/items", json={"type": "TASK", "title": "x"}, headers={"Origin": "null"})
    assert response.status_code == 403


def test_a_foreign_origin_cannot_delete_or_patch(client):
    deleted = client.delete("/api/items/1", headers={"Origin": "https://evil.example"})
    assert deleted.status_code == 403
    patched = client.patch(
        "/api/settings",
        json={"key": "language", "value": "en"},
        headers={"Origin": "https://evil.example"},
    )
    assert patched.status_code == 403


def test_the_guard_defaults_to_loopback_only():
    from guppi.web import guard

    # the autouse fixture widens LOCAL_HOSTS for the test client; the source default is loopback
    source = inspect.getsource(guard)
    assert 'LOCAL_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})' in source
    assert "testserver" not in source


def test_the_allowed_hosts_are_configurable():
    app = create_app(allowed_hosts=frozenset({"only.example"}))
    with TestClient(app) as strict:
        assert strict.get("/api/health", headers={"Host": "only.example"}).status_code == 200
        assert strict.get("/api/health", headers={"Host": "127.0.0.1"}).status_code == 403


def test_a_stored_secret_can_be_cleared_explicitly(client):
    settings_service.set("atlassian_token", "stored")
    response = client.patch("/api/settings", json={"key": "atlassian_token", "clear": True})
    assert response.status_code == 200
    assert settings_service.get("atlassian_token") in (None, "")
    fields = {f["key"]: f for g in response.json()["groups"] for f in g["fields"]}
    assert fields["atlassian_token"]["is_set"] is False


def test_clear_is_refused_for_a_setting_that_is_not_a_secret(client):
    settings_service.set("atlassian_email", "a@b.c")
    response = client.patch("/api/settings", json={"key": "atlassian_email", "clear": True})
    assert response.status_code == 400
    assert settings_service.get("atlassian_email") == "a@b.c"


def test_a_stored_http_site_is_named_in_the_atlassian_status(client):
    settings_service.set("atlassian_url", "http://x.atlassian.net")
    settings_service.set("atlassian_email", "a@b.c")
    settings_service.set("atlassian_token", "t")
    status = client.get("/api/settings").json()["status"]["atlassian"]
    assert "https://" in status
    settings_service.set("atlassian_url", "https://x.atlassian.net")
    status = client.get("/api/settings").json()["status"]["atlassian"]
    assert "https://" not in status


# --- on the phone every app can reach 127.0.0.1: a token only GUPPI's own app holds (E169) ---------------------

@pytest.fixture
def phone_client(monkeypatch):
    monkeypatch.setenv("GUPPI_ACCESS_TOKEN", "s3cret-token")
    monkeypatch.setattr(colibri, "list_models", lambda: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


def test_with_an_access_token_a_request_without_it_is_refused(phone_client):
    assert phone_client.get("/api/health").status_code == 403
    assert phone_client.get("/api/health", headers={"X-Guppi-Token": "wrong"}).status_code == 403


def test_the_token_opens_the_api_as_a_header_or_as_the_webviews_cookie(phone_client):
    assert phone_client.get("/api/health", headers={"X-Guppi-Token": "s3cret-token"}).status_code == 200
    phone_client.cookies.set("guppi_token", "s3cret-token")
    assert phone_client.get("/api/health").status_code == 200


def test_without_a_token_the_desktop_works_as_before(client):
    assert client.get("/api/health").status_code == 200


def test_the_apps_own_start_check_carries_the_token(monkeypatch):
    from guppi.web import main

    seen = []

    class Answer:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def urlopen(request, timeout):
        seen.append(request.get_header("X-guppi-token"))
        return Answer()

    monkeypatch.setenv("GUPPI_ACCESS_TOKEN", "s3cret-token")
    monkeypatch.setattr(main.urllib.request, "urlopen", urlopen)
    assert main._wait_for_server("http://127.0.0.1:8765/api/health", timeout=1)
    assert seen == ["s3cret-token"]
