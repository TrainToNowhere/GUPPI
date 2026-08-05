"""The audio devices in the settings form.

Built against a stub page like the chat tests: enough to catch the two things
that break here — a form that cannot be built on a machine without sound, and a
save that does not store what the dropdowns show.
"""

from __future__ import annotations

import flet as ft
import pytest

from mindunload.services import settings as settings_service
from mindunload.services import voice
from mindunload.ui.views.settings_view import SettingsView


class FakePage:
    def __init__(self) -> None:
        self.overlay: list = []
        self.snackbars: list = []

    def open(self, control) -> None:
        self.snackbars.append(control)

    def update(self) -> None:
        pass


@pytest.fixture
def view(monkeypatch):
    monkeypatch.setattr(
        voice, "list_input_devices", lambda: ["HD Webcam Mic", "Monitor of Speakers"]
    )
    monkeypatch.setattr("mindunload.services.ollama_check.list_models", lambda url: [])
    return SettingsView(FakePage(), on_saved=lambda: None)


def _options(field: ft.Dropdown) -> list[str]:
    return [option.key for option in field.options]


def test_the_recording_devices_are_offered(view):
    assert _options(view.audio_input_dd) == ["", "HD Webcam Mic", "Monitor of Speakers"]
    assert _options(view.system_audio_dd) == ["", "HD Webcam Mic", "Monitor of Speakers"]


def test_both_devices_start_out_unset(view):
    """Default: the system default microphone, and no system sound at all."""
    assert view.audio_input_dd.value == ""
    assert view.system_audio_dd.value == ""


def test_the_chosen_devices_are_saved(view):
    view.audio_input_dd.value = "HD Webcam Mic"
    view.system_audio_dd.value = "Monitor of Speakers"

    view._save(None)

    assert settings_service.get("audio_input_device") == "HD Webcam Mic"
    assert settings_service.get("system_audio_device") == "Monitor of Speakers"


def test_a_configured_device_that_is_unplugged_stays_in_the_list(monkeypatch):
    """Opening the settings without the headset must not drop it from the setting."""
    settings_service.set("audio_input_device", "USB Headset")
    monkeypatch.setattr(voice, "list_input_devices", lambda: ["HD Webcam Mic"])
    monkeypatch.setattr("mindunload.services.ollama_check.list_models", lambda url: [])

    view = SettingsView(FakePage(), on_saved=lambda: None)

    assert view.audio_input_dd.value == "USB Headset"
    assert "USB Headset" in _options(view.audio_input_dd)


def test_a_machine_without_sound_still_builds_the_form(monkeypatch):
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    monkeypatch.setattr("mindunload.services.ollama_check.list_models", lambda url: [])

    view = SettingsView(FakePage(), on_saved=lambda: None)

    assert _options(view.audio_input_dd) == [""]


def test_a_monitor_input_is_suggested_while_the_system_sound_is_off(view):
    hint = view._audio_hint(["HD Webcam Mic", "Monitor of Speakers"])

    assert "Monitor of Speakers" in hint


def test_nothing_is_suggested_once_a_device_is_chosen(view):
    view.system_audio_dd.value = "Monitor of Speakers"

    hint = view._audio_hint(["HD Webcam Mic", "Monitor of Speakers"])

    assert "Monitor of Speakers" not in hint
