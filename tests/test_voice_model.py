"""How the Whisper model is loaded.

Two things matter here: the cached model must be used without going online (the
app is local-first and has to work offline), and faster-whisper must not draw
tqdm progress bars onto whatever stdout it finds.
"""

import sys
import types

import pytest

from mindunload.services.voice import DEFAULT_WHISPER_MODEL, VoiceCapture


class FakeWhisperModel:
    """Records how it was constructed; raises on the cached attempt on demand."""

    instances: list[dict] = []
    fail_local_only = False

    def __init__(self, name, **kwargs):
        FakeWhisperModel.instances.append({"name": name, **kwargs})
        if kwargs.get("local_files_only") and FakeWhisperModel.fail_local_only:
            raise OSError("model not found in cache")


@pytest.fixture
def fake_whisper(monkeypatch):
    FakeWhisperModel.instances = []
    FakeWhisperModel.fail_local_only = False
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = FakeWhisperModel
    monkeypatch.setitem(sys.modules, "faster_whisper", module)
    return FakeWhisperModel


@pytest.fixture
def progress_bar_calls(monkeypatch):
    calls = []
    utils = types.ModuleType("huggingface_hub.utils")
    utils.disable_progress_bars = lambda: calls.append(True)
    hub = types.ModuleType("huggingface_hub")
    hub.utils = utils
    monkeypatch.setitem(sys.modules, "huggingface_hub", hub)
    monkeypatch.setitem(sys.modules, "huggingface_hub.utils", utils)
    return calls


def test_cached_model_is_loaded_without_touching_the_network(fake_whisper, progress_bar_calls):
    VoiceCapture()._load_model("small")

    assert len(fake_whisper.instances) == 1
    assert fake_whisper.instances[0] == {
        "name": "small",
        "device": "cpu",
        "compute_type": "int8",
        "local_files_only": True,
    }


def test_a_missing_model_falls_back_to_downloading_it(fake_whisper, progress_bar_calls):
    fake_whisper.fail_local_only = True

    VoiceCapture()._load_model("small")

    assert len(fake_whisper.instances) == 2
    assert fake_whisper.instances[0]["local_files_only"] is True
    assert "local_files_only" not in fake_whisper.instances[1]


def test_progress_bars_are_switched_off_before_loading(fake_whisper, progress_bar_calls):
    """tqdm renders straight onto stdout — a download nobody asked to watch."""
    VoiceCapture()._load_model("small")

    assert progress_bar_calls == [True]


def test_switching_the_model_does_not_keep_the_old_one_in_ram(fake_whisper, progress_bar_calls, monkeypatch):
    """The models are large; only the configured one is ever used again."""
    from mindunload.services import settings
    from mindunload.services import voice

    voice._model_cache.clear()
    monkeypatch.setattr(settings, "get", lambda key: "small")
    VoiceCapture()._model()
    monkeypatch.setattr(settings, "get", lambda key: "medium")
    VoiceCapture()._model()

    assert list(voice._model_cache) == ["medium"]


def test_the_default_model_is_offered_in_the_settings():
    """The default and the settings list must not drift apart: a model the app
    uses but does not offer is a model nobody can change."""
    from mindunload.services import settings
    from mindunload.services import voice

    assert DEFAULT_WHISPER_MODEL == "large-v3-turbo"
    assert DEFAULT_WHISPER_MODEL in voice.WHISPER_MODELS
    assert settings.DEFAULTS["whisper_model"] == DEFAULT_WHISPER_MODEL


def test_the_configured_model_name_is_used(fake_whisper, progress_bar_calls, monkeypatch):
    from mindunload.services import settings

    monkeypatch.setattr(settings, "get", lambda key: "medium" if key == "whisper_model" else None)
    assert VoiceCapture()._load_model(settings.get("whisper_model") or DEFAULT_WHISPER_MODEL) is not None
    assert fake_whisper.instances[0]["name"] == "medium"
