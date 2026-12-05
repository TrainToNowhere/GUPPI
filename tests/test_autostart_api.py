"""The autostart button in the settings.

The login entry itself is covered by tests/test_autostart.py. Here it is the
API behind the button in the settings: it has to report what is there now, and
it has to write (or remove) the entry without the user leaving the app.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from guppi.services import autostart
from guppi.web.app import create_app


@pytest.fixture(autouse=True)
def the_default_data_folder(monkeypatch):
    """The login entry belongs to the app on its default data folder; conftest points every test elsewhere."""
    monkeypatch.delenv("GUPPI_DATA_DIR", raising=False)


def _client():
    return TestClient(create_app())


def test_the_api_reports_the_state_of_the_login_entry(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    with _client() as client:
        data = client.get("/api/autostart").json()

    assert data["supported"] is True
    assert data["enabled"] is False
    assert data["path"].endswith("guppi.desktop")


def test_the_button_writes_the_entry_and_removes_it_again(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    with _client() as client:
        written = client.post("/api/autostart", json={"enabled": True}).json()
        assert written["enabled"] is True
        assert autostart.desktop_path().is_file()
        assert autostart.is_enabled()

        state = client.get("/api/autostart").json()
        assert state["enabled"] is True

        removed = client.post("/api/autostart", json={"enabled": False}).json()
        assert removed["enabled"] is False
        assert not autostart.desktop_path().exists()

        state = client.get("/api/autostart").json()
        assert state["enabled"] is False


def test_the_entry_keeps_the_command_of_the_running_installation(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    with _client() as client:
        client.post("/api/autostart", json={"enabled": True})

    content = autostart.desktop_path().read_text()
    assert "guppi.web.main" in content
    assert autostart.MARKER in content


def test_a_desktop_without_autostart_says_so(monkeypatch):
    monkeypatch.setattr(autostart, "is_supported", lambda: False)

    with _client() as client:
        state = client.get("/api/autostart").json()
        assert state["supported"] is False
        response = client.post("/api/autostart", json={"enabled": True})
        assert response.status_code == 501


def test_an_instance_on_another_data_folder_says_why_it_will_not_write(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path / "scratch"))

    with _client() as client:
        response = client.post("/api/autostart", json={"enabled": True})

    assert response.status_code == 409
    assert "GUPPI_DATA_DIR" in response.json()["detail"]
    assert not autostart.desktop_path().exists()
