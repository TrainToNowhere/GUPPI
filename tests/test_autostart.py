"""Starting with the desktop session — the login entry, not a hidden installer."""

from __future__ import annotations

from mindunload.services import autostart
from mindunload.services import settings as settings_service


def test_enable_writes_a_login_entry(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))

    path = autostart.enable()

    assert path == tmp_path / "autostart" / "mindunload.desktop"
    assert path.is_file()
    assert autostart.is_enabled()
    content = path.read_text()
    assert "Exec=" in content and "mindunload.web.main" in content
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

