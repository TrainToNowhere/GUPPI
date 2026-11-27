"""The native meeting recorder behind the chat (spec 2026-11-27).

The server records the microphone and the system sound as two tracks, which is
what lets a meeting transcript tell "Ich" from "Andere". A fake recorder stands
in for the sound devices here.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from guppi.db.models import CaptureMode
from guppi.llm import colibri
from guppi.services import voice
from guppi.web import app as web_app
from guppi.web.app import create_app

LOCAL = ("127.0.0.1", 50000)


class FakeRecorder:
    def __init__(self, fail: Exception | None = None):
        self.fail = fail
        self.begun = False
        self.finished_with: str | None = None
        self.recording = False
        self.elapsed_seconds = 0.0

    def begin_recording(self) -> None:
        if self.fail is not None:
            raise self.fail
        self.begun = self.recording = True
        self.elapsed_seconds = 3.5

    def finish_recording(self, extra_text: str = "") -> None:
        self.finished_with = extra_text
        self.recording = False


@pytest.fixture
def made(monkeypatch):
    """The recorders the app builds, and how it builds them."""
    built: list[FakeRecorder] = []
    state = {"fail": None}

    def factory():
        recorder = FakeRecorder(state["fail"])
        built.append(recorder)
        return recorder

    monkeypatch.setattr(web_app, "_meeting_recorder", factory)
    monkeypatch.setattr(voice, "audio_available", lambda: True)
    monkeypatch.setattr(colibri, "list_models", lambda: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    return type("Made", (), {"built": built, "state": state})


@pytest.fixture
def local(made):
    with TestClient(create_app(), client=LOCAL) as test_client:
        yield test_client


def test_idle_the_status_offers_native_recording(local):
    assert local.get("/api/voice/meeting").json() == {"native": True, "recording": False, "seconds": 0.0}


def test_a_started_meeting_records_until_it_is_stopped_with_the_screen_notes(local, made):
    assert local.post("/api/voice/meeting/start").json() == {"recording": True}
    status = local.get("/api/voice/meeting").json()
    assert status["recording"] is True and status["seconds"] == 3.5

    assert local.post("/api/voice/meeting/stop", json={"screen_text": "Folie: Budget"}).json() == {"recording": False}

    assert made.built[0].finished_with == "Folie: Budget"
    assert local.get("/api/voice/meeting").json()["recording"] is False


def test_a_second_start_while_one_runs_is_refused(local, made):
    local.post("/api/voice/meeting/start")

    assert local.post("/api/voice/meeting/start").status_code == 409
    assert len(made.built) == 1


def test_stopping_with_nothing_running_is_refused(local):
    assert local.post("/api/voice/meeting/stop").status_code == 409


def test_a_device_that_will_not_open_says_why_and_leaves_the_slot_free(local, made):
    made.state["fail"] = voice.VoiceUnavailable("PortAudioError: device busy")

    response = local.post("/api/voice/meeting/start")

    assert response.status_code == 503
    assert "device busy" in response.json()["detail"]
    assert local.get("/api/voice/meeting").json()["recording"] is False


def test_a_page_opened_elsewhere_records_in_its_browser_not_here(made):
    """The server's microphone is not the user's when the page comes from another machine."""
    with TestClient(create_app(), client=("192.168.1.20", 50000)) as remote:
        assert remote.get("/api/voice/meeting").json()["native"] is False
        assert remote.post("/api/voice/meeting/start").status_code == 403
    assert made.built == []


def test_without_the_audio_extras_there_is_no_native_recording(local, monkeypatch):
    monkeypatch.setattr(voice, "audio_available", lambda: False)

    assert local.get("/api/voice/meeting").json()["native"] is False


def test_the_real_factory_builds_a_listening_meeting_recorder():
    recorder = web_app._meeting_recorder()

    assert recorder.mode is CaptureMode.MEETING
    assert recorder.keep_audio and recorder.system_audio and not recorder.screen_watch
