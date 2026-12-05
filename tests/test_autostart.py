"""Starting with the desktop session — the login entry, not a hidden installer."""

from __future__ import annotations

import pytest

from guppi.services import autostart
from guppi.services import settings as settings_service


@pytest.fixture(autouse=True)
def the_default_data_folder(monkeypatch):
    """The login entry belongs to the app on its default data folder; conftest points every test elsewhere."""
    monkeypatch.delenv("GUPPI_DATA_DIR", raising=False)


def test_enable_writes_a_login_entry(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    path = autostart.enable()

    assert path == tmp_path / "autostart" / "guppi.desktop"
    assert path.is_file()
    assert autostart.is_enabled()
    content = path.read_text()
    assert "Exec=" in content and "guppi.web.main" in content
    assert autostart.MARKER in content


def test_disable_removes_only_our_entry(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    autostart.enable()

    autostart.disable()

    assert not autostart.desktop_path().exists()


def test_a_foreign_file_is_left_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = autostart.desktop_path()
    path.parent.mkdir(parents=True)
    path.write_text("[Desktop Entry]\nName=Something else\n")

    autostart.disable()

    assert path.exists()


def test_ensure_follows_the_setting(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    settings_service.set("autostart", "1")
    autostart.ensure()
    assert autostart.is_enabled()

    settings_service.set("autostart", "0")
    autostart.ensure()
    assert not autostart.desktop_path().exists()


def test_the_entry_is_rewritten_when_the_python_changed(monkeypatch, tmp_path):
    """A moved virtualenv must not leave a login entry pointing at nothing."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    path = autostart.enable()
    path.write_text(path.read_text().replace("Exec=", "Exec=/old/python "))

    autostart.enable()

    assert "Exec=/old/python " not in path.read_text()



# --- an instance on another data folder (2026-11-27) --------------------------
# A fresh clone started with GUPPI_DATA_DIR rewrote the user's login entry to its own
# throwaway interpreter: the next login would have started the copy, not the app.


def test_an_instance_on_another_data_folder_leaves_the_login_entry_alone(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    path = autostart.desktop_path()
    path.parent.mkdir(parents=True)
    path.write_text("[Desktop Entry]\nExec=/the/real/app\n" + autostart.MARKER + "\n")
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path / "scratch"))

    settings_service.set("autostart", "1")
    autostart.ensure()
    assert autostart.enable() is None
    settings_service.set("autostart", "0")
    autostart.ensure()
    autostart.disable()

    assert "/the/real/app" in path.read_text()


def test_the_default_folder_named_explicitly_is_still_the_app(monkeypatch, tmp_path):
    from platformdirs import user_data_dir

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("GUPPI_DATA_DIR", user_data_dir("GUPPI", appauthor=False))

    assert autostart.enable() is not None
