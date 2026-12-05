"""GUPPI on an Android phone (E169): the cloud is the model, the phone's notifications are the reminders."""

from __future__ import annotations

import asyncio

import pytest

from guppi import device
from guppi.llm import colibri, openrouter
from guppi.llm.client import Routed
from guppi.services import announce, reminders, settings


@pytest.fixture
def android(monkeypatch):
    monkeypatch.setattr(device, "on_android", lambda: True)
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(device, "notify", lambda title, body: shown.append((title, body)) or True)
    return shown


def test_on_the_phone_every_input_may_go_to_the_cloud_once_key_and_model_are_set(android):
    on, key, model, minimum = openrouter.settings_state()
    assert on is True and minimum == 0 and not key and not model
    settings.set("openrouter_enabled", "0")
    assert openrouter.settings_state()[0] is False  # switched off by hand, it stays off


def test_on_the_desktop_the_cloud_stays_off_and_for_long_inputs_only():
    on, _, _, minimum = openrouter.settings_state()
    assert on is False and minimum == openrouter.DEFAULT_MIN_CHARS


def test_without_a_cloud_model_a_phone_capture_waits_with_a_reason(android):
    with pytest.raises(openrouter.EngineUnreachable, match="Cloud"):
        Routed()._local().generate("ask_answer", "s", "u", "m")


def test_the_phone_never_asks_colibri_for_its_model(android, monkeypatch):
    from guppi.pipeline import _model

    monkeypatch.setattr(colibri, "served_model", lambda: pytest.fail("asked colibri"))
    assert _model() == ""
    settings.set("model_standard", "x")
    assert _model() == "x"


def test_a_reminder_on_the_phone_is_a_phone_notification_and_no_sound(android, monkeypatch):
    monkeypatch.setattr(announce, "_chime", lambda *a: pytest.fail("chimed"))
    settings.set(announce.SETTING_KEY, announce.CHIME)

    assert asyncio.run(reminders.notify("Zahnarzt", "10:00")) is True
    assert android == [("Zahnarzt", "10:00")]


def test_off_the_phone_device_notify_says_it_did_nothing():
    assert device.on_android() is False
    assert device.notify("t", "b") is False


def test_the_phone_settings_leave_out_what_only_a_desktop_has(android, monkeypatch):
    from guppi.services import screens
    from guppi.web import settings_schema

    monkeypatch.setattr(screens, "monitors", lambda: pytest.fail("asked for monitors"))
    keys = [field["key"] for group in settings_schema.build()["groups"] for field in group["fields"]]

    assert not set(keys) & settings_schema.DESKTOP_ONLY
    assert {"language", "reminder_leads", "openrouter_api_key", "openrouter_model", "mail_sync_secret"} <= set(keys)


def test_the_phone_cloud_switch_sends_every_input_and_has_no_length_threshold(android):
    from guppi.web import settings_schema

    fields = {field["key"]: field for group in settings_schema.build()["groups"] for field in group["fields"]}

    assert fields["openrouter_enabled"]["label"] == "Eingaben an OpenRouter schicken"
    assert "openrouter_min_chars" not in fields


def test_the_phone_settings_keep_export_and_import_without_the_backup_folder(android):
    from guppi.web import settings_schema

    schema = settings_schema.build()
    data = next(group for group in schema["groups"] if group["key"] == "data")

    assert schema["phone"] is True
    assert data["fields"][0]["key"] == "transfer" and data["fields"][0]["kind"] == "actions"
    assert data["fields"][0]["section"] == "Sicherung"


def test_the_desktop_settings_have_no_phone_transfer_row():
    from guppi.web import settings_schema

    schema = settings_schema.build()
    keys = [field["key"] for group in schema["groups"] for field in group["fields"]]

    assert schema["phone"] is False
    assert "transfer" not in keys and "export_keep" in keys


def test_a_dictation_on_the_phone_is_not_transcribed_by_faster_whisper(android, monkeypatch):
    from guppi.services import voice

    asked = []
    monkeypatch.setattr(device, "transcribe", lambda path, language: asked.append((path, language)) or ("Milch kaufen", 2.5))
    monkeypatch.setattr(voice.VoiceCapture, "_model", lambda self: pytest.fail("asked faster-whisper"))

    assert voice.transcribe_file("/data/rec.webm") == ("Milch kaufen", 2.5)
    assert asked == [("/data/rec.webm", "de")]


def test_off_the_phone_device_transcribe_refuses():
    with pytest.raises(RuntimeError):
        device.transcribe("/tmp/x.webm", "de")


def test_a_phone_dictation_goes_to_the_cloud(android, monkeypatch):
    from guppi.llm import cloud_media

    monkeypatch.setattr(cloud_media, "transcribe", lambda path, language: ("Milch kaufen", 3.0))

    assert device.transcribe("/data/rec.webm", "de") == ("Milch kaufen", 3.0)


def test_the_phone_says_the_cloud_is_missing_not_a_local_model(android):
    import asyncio

    from guppi.web import runtime

    loop = runtime.Runtime.__new__(runtime.Runtime)
    loop.events = runtime.EventBus()
    asyncio.run(loop._on_engine_waiting())

    message = loop.events.since(0)[0]["message"]
    assert "Cloud" in message and "Einstellungen" in message


def test_the_phone_ui_gets_the_phone_wording_of_a_waiting_capture(android, monkeypatch):
    from fastapi.testclient import TestClient

    from guppi.llm import colibri
    from guppi.services import voice
    from guppi.web.app import create_app

    monkeypatch.setattr(colibri, "list_models", lambda: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as client:
        strings = client.get("/api/bootstrap").json()["strings"]

    assert "colibri" not in strings["chat.waiting"] and "Cloud" in strings["chat.waiting"]


def test_the_desktop_ui_keeps_the_colibri_wording():
    from guppi import i18n

    assert "colibri" in i18n.strings_for("de")["chat.waiting"]


@pytest.mark.parametrize("lang", ["de", "en"])
def test_the_phone_faq_on_models_does_not_send_the_reader_to_colibri(android, lang):
    from guppi import i18n

    strings = i18n.strings_for(lang)
    answers = {key: text for key, text in strings.items() if key.startswith("faq.models.") and key.endswith(".a")}

    assert answers
    for key, text in answers.items():
        assert "make doctor" not in text and "coli web" not in text, key
        assert "Lokale Modelle" not in text and "Local models" not in text, key
        if key != "faq.models.colibri.a":
            assert "colibri" not in text, key
