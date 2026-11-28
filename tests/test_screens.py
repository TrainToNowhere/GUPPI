"""Screen snapshots during a meeting, and what becomes of them.

The pieces that can be tested without a desktop portal and without a real
screenshot: where the pictures are filed, how their text joins the transcript,
what happens to both when the recording is deleted — and that the chat only
offers the button where a snapshot makes sense.

The capture itself is measured elsewhere (portal: ~0.5 s per picture, OCR: 2 s
per 1920x1080 frame, Latin model: 12 of 12 lines of a German slide verbatim).
"""

from __future__ import annotations

import json
from pathlib import Path
from datetime import datetime

import pytest
from conftest import FakeLlmClient

from guppi import paths
from guppi.db.models import CaptureMode
from guppi.i18n import t
from guppi.pipeline import Pipeline
from guppi.services import capture as capture_service
from guppi.services import screens
from guppi.services import voice
from guppi.services.screens import Snapshot


@pytest.fixture(autouse=True)
def temp_data_dir(tmp_path, monkeypatch):
    """Pictures and sidecars go where every other file of the app would go —
    which in a test is a temporary directory, never the user's data dir."""
    from guppi import paths

    monkeypatch.setattr(paths, "data_dir", lambda: tmp_path)


@pytest.fixture
def shot():
    return Snapshot(
        at=datetime(2026, 10, 29, 12, 31),
        text="• Gesamtbudget bleibt bei 40.000 €\n• Rabatt: 8 %",
        png=b"\x89PNG\r\n\x1a\nfake",
    )


def _recording(mode=CaptureMode.MEETING, snapshots=()):
    """A recording on disk, the way the meeting recorder makes one."""
    audio = paths.recordings_dir() / "meeting-20261029-123000.wav"
    audio.write_bytes(b"RIFF")
    return capture_service.start_recording(
        mode, audio_path=str(audio), audio_seconds=120.0, snapshots=list(snapshots)
    )


def _key(capture) -> str:
    return capture_service._screen_key(capture)


# --- where the pictures go ------------------------------------------------


def test_a_snapshot_is_written_next_to_the_recording(shot):
    capture = _recording(snapshots=[shot])

    files = sorted(Path(entry["path"]).name for entry in screens.stored(_key(capture)))

    assert files == ["meeting-20261029-123000-screen-0.png"]


def test_the_text_of_a_snapshot_is_remembered_with_its_clock_time(shot):
    capture = _recording(snapshots=[shot])

    assert screens.count(_key(capture)) == 1
    entry = screens.stored(_key(capture))[0]
    assert entry["text"].startswith("• Gesamtbudget")
    assert entry["at"] == "2026-10-29T12:31:00"


def test_a_recording_without_snapshots_writes_nothing(shot):
    capture = _recording()

    assert screens.count(_key(capture)) == 0
    assert screens.section(_key(capture)) == ""


def test_pictures_are_deleted_with_the_recording(shot):
    capture = _recording(snapshots=[shot])
    paths = [Path(entry["path"]) for entry in screens.stored(_key(capture))]
    assert paths and all(path.exists() for path in paths)

    capture_service.discard_recording(capture.id)

    assert not any(path.exists() for path in paths)
    assert screens.count(_key(capture)) == 0


# --- what lands in the transcript ----------------------------------------


def test_the_screen_text_is_added_to_the_transcript_after_the_speech(shot):
    capture = _recording(snapshots=[shot])

    capture_service.finish_transcript(capture.id, "Ich: das Budget bleibt.\nAndere: gut.")

    text = capture_service.get(capture.id).raw_text
    assert text.startswith("Ich: das Budget bleibt.")
    assert text.index("Bildschirm (12:31):") > text.index("Andere: gut")
    assert "40.000 €" in text


def test_the_screen_block_is_marked_as_screen_and_not_as_a_speaker(shot):
    """The condensing model must not put a slide in somebody's mouth."""
    capture = _recording(snapshots=[shot])

    capture_service.finish_transcript(capture.id, "Ich: dazu Folie 3.")

    block = screens.section(_key(capture))
    assert block.startswith("Bildschirm (12:31):")
    assert "Ich:" not in block
    assert "\n• Rabatt: 8 %" in block


def test_a_recording_of_nothing_but_screens_still_carries_them(shot):
    capture = _recording(snapshots=[shot])

    capture_service.finish_transcript(capture.id, "")

    assert capture_service.get(capture.id).raw_text.startswith("Bildschirm (12:31):")


def test_several_snapshots_stay_in_the_order_they_were_taken():
    shots = [
        Snapshot(at=datetime(2026, 10, 29, 12, 31), text="Budget", png=b"a"),
        Snapshot(at=datetime(2026, 10, 29, 12, 40), text="Lieferung", png=b"b"),
    ]
    capture = _recording(snapshots=shots)

    capture_service.finish_transcript(capture.id, "Andere: weiter.")

    text = capture_service.get(capture.id).raw_text
    assert text.index("Bildschirm (12:31):") < text.index("Bildschirm (12:40):")


def test_the_transcript_reaches_the_meeting_prompt_with_the_screen_blocks(shot):
    """End to end: a snapshot taken during a recording shows up in the call."""
    capture = _recording(snapshots=[shot])
    capture_service.finish_transcript(capture.id, "Ich: das Budget bleibt bei 40k.")
    text = capture_service.get(capture.id).raw_text

    client = FakeLlmClient({"meeting_notes": ["# Budget\n\n## Zahlen\n40k"], "meeting_meta": []})
    Pipeline(client).process_meeting(text)

    feature, user = client.calls[0]
    assert feature == "meeting_notes"
    assert "Bildschirm (12:31):" in user
    assert "Rabatt: 8 %" in user


# --- the recorder ---------------------------------------------------------


def test_the_recorder_collects_snapshots_for_the_running_recording(monkeypatch, shot):
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING)
    monkeypatch.setattr(screens, "take", lambda: shot)

    assert recorder.take_snapshot() == shot
    assert recorder.snapshots == [shot]


def test_a_new_recording_starts_without_the_old_pictures(monkeypatch, shot):
    monkeypatch.setattr(voice.VoiceCapture, "_require_audio_deps", staticmethod(lambda: None))
    monkeypatch.setattr(voice.VoiceCapture, "_begin", lambda self: None)
    monkeypatch.setattr(screens, "take", lambda: shot)
    recorder = voice.VoiceCapture(mode=CaptureMode.MEETING)
    recorder.take_snapshot()

    recorder.begin_recording()

    assert recorder.snapshots == []


# --- the sidecar ----------------------------------------------------------


def test_a_broken_sidecar_is_not_an_error(shot):
    capture = _recording(snapshots=[shot])
    screens.sidecar_of(_key(capture)).write_text("{nicht json")

    assert screens.stored(_key(capture)) == []
    assert screens.section(_key(capture)) == ""


def test_the_sidecar_is_json_the_next_start_can_read(shot):
    capture = _recording(snapshots=[shot])

    data = json.loads(screens.sidecar_of(_key(capture)).read_text())

    assert data[0]["path"].endswith("meeting-20261029-123000-screen-0.png")
    assert data[0]["degraded"] is False


# --- reading the text: no angle guess on a screen (#1361) -------------------


def _upright_png() -> bytes:
    import io

    from PIL import Image, ImageDraw

    image = Image.new("RGB", (40, 20), (255, 255, 255))
    ImageDraw.Draw(image).rectangle((0, 0, 9, 9), fill=(0, 0, 0))  # a mark in the top left corner
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _is_turned(png: bytes) -> bool:
    import io

    from PIL import Image

    with Image.open(io.BytesIO(png)) as image:
        return image.convert("L").getpixel((39, 19)) < 128  # the mark moved to the bottom right


def test_the_recognizer_is_built_without_the_angle_classifier(monkeypatch):
    """The classifier turned a plain line of a screen upside down and lost it
    (measured: "Papier umgestellt. …" read as "e e n e een", score 0.38)."""
    import sys
    import types

    from guppi.services import screens

    built = {}

    class FakeRapidOCR:
        def __init__(self, **kwargs):
            built.update(kwargs)

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", types.SimpleNamespace(RapidOCR=FakeRapidOCR))
    monkeypatch.setattr(screens, "_engine", None)
    monkeypatch.setattr(screens, "_fetch_model", lambda: (None, None))

    screens._recognizer()

    assert built.get("use_angle_cls") is False


def test_an_upright_picture_is_read_once():
    from guppi.services import screens

    calls = []

    def engine(png):
        calls.append(_is_turned(png))
        return [[[[0, 0], [30, 0], [30, 10], [0, 10]], "Erster Punkt", "0.9"]] * 3, None

    result = screens._read(engine, _upright_png())

    assert calls == [False]
    assert len(result) == 3


def test_a_picture_that_reads_as_almost_nothing_is_tried_upside_down():
    """Without the classifier an upside-down photo of a page reads as one
    stray word (measured: 1 line, 5 characters) — turned, it is the page."""
    from guppi.services import screens

    line = [[[0, 0], [30, 0], [30, 10], [0, 10]], "Erster Punkt", "0.9"]

    def engine(png):
        return ([line] * 4 if _is_turned(png) else [line[:1] + ["xo", "0.5"]]), None

    result = screens._read(engine, _upright_png())

    assert len(result) == 4


def test_the_turned_reading_is_kept_only_when_it_finds_more():
    from guppi.services import screens

    seen = []

    def engine(png):
        seen.append(_is_turned(png))
        return (None if _is_turned(png) else [[[[0, 0], [30, 0], [30, 10], [0, 10]], "Hallo", "0.9"]]), None

    result = screens._read(engine, _upright_png())

    assert seen == [False, True]
    assert [entry[1] for entry in result] == ["Hallo"]


# --- E91: upside down, judged by how sure the reading is --------------------

_BOX = [[0, 0], [30, 0], [30, 10], [0, 10]]


def test_a_weak_reading_of_several_lines_is_tried_upside_down():
    """Measured (orientation_probe): a pale photo upside down reads as 3 lines
    of noise at a mean score of 0.65 — enough lines to pass the old "almost
    nothing" test, so it was never turned and gave 0 of 30 lines."""
    from guppi.services import screens

    noise = [[_BOX, "uo!ss", "0.65"]] * 3
    page = [[_BOX, "Projektstatus Relaunch", "0.9"]] * 29

    def engine(png):
        return (page if _is_turned(png) else noise), None

    assert len(screens._read(engine, _upright_png())) == 29


def test_a_weak_reading_is_kept_when_turning_reads_even_less():
    from guppi.services import screens

    blurry = [[_BOX, "Rechnung Müller 4,90", "0.7"]] * 5
    noise = [[_BOX, "x", "0.5"]] * 2

    def engine(png):
        return (noise if _is_turned(png) else blurry), None

    assert [entry[1] for entry in screens._read(engine, _upright_png())] == ["Rechnung Müller 4,90"] * 5


def test_a_sure_screen_is_never_read_twice():
    from guppi.services import screens

    calls = []

    def engine(png):
        calls.append(_is_turned(png))
        return [[_BOX, "Erster Punkt", "0.9"]] * 29, None

    screens._read(engine, _upright_png())
    assert calls == [False]


def test_a_photo_turned_only_in_its_exif_is_read_upright(monkeypatch):
    """A phone stores "upside down" as EXIF orientation 3 and leaves the pixels
    as they were taken; the recognizer sees pixels."""
    import io

    from PIL import Image

    from guppi.services import screens

    with Image.open(io.BytesIO(_upright_png())) as image:
        flipped = image.rotate(180)  # the pixels as the camera stored them
        exif = Image.Exif()
        exif[0x0112] = 3  # Orientation: rotate 180 to show
        buffer = io.BytesIO()
        flipped.save(buffer, format="JPEG", exif=exif.tobytes(), quality=95)
    seen = []

    def ocr(png):
        seen.append(_is_turned(png))
        return "Erster Punkt", False

    monkeypatch.setattr(screens, "ocr", ocr)
    shot = screens.snapshot_of(buffer.getvalue())
    assert seen == [False]  # shown upright, read upright, once
    assert not _is_turned(shot.png)  # and kept the way it is shown


# --- every turn: 90°, 180°, 270° (E92) ---------------------------------------

_WIDE = [[0, 0], [120, 0], [120, 14], [0, 14]]
_TALL = [[0, 0], [14, 0], [14, 120], [0, 120]]


def _turn_of(png: bytes) -> int:
    """Which way the test picture was turned, from where its corner mark went."""
    import io

    from PIL import Image

    with Image.open(io.BytesIO(png)) as image:
        image = image.convert("L")
        w, h = image.size
        corners = {0: (0, 0), 90: (0, h - 1), 180: (w - 1, h - 1), 270: (w - 1, 0)}
        return next((turn for turn, xy in corners.items() if image.getpixel(xy) < 128), -1)


def test_a_page_read_in_tall_boxes_is_turned_until_its_lines_lie_flat():
    """Measured (orientation_probe): turned by 270° a page reads *surely* (0.84–0.90)
    in tall boxes — the recognizer turns tall crops itself — yet loses up to 10
    of 30 lines. The shape of the boxes says the picture lies on its side."""
    from guppi.services import screens

    seen = []

    def engine(png):
        turn = _turn_of(png)
        seen.append(turn)
        if turn == 90:  # this turn brings the page upright
            return [[_WIDE, "Projektstatus Relaunch Woche 47", "0.9"]] * 30, None
        return [[_TALL, "Projektstatus", "0.88"]] * 20, None

    result = screens._read(engine, _upright_png())
    assert [entry[1] for entry in result] == ["Projektstatus Relaunch Woche 47"] * 30
    assert sorted(seen) == [0, 90, 180, 270]


def test_a_flat_sure_reading_is_never_turned():
    from guppi.services import screens

    seen = []

    def engine(png):
        seen.append(_turn_of(png))
        return [[_WIDE, "Erster Punkt", "0.9"]] * 29, None

    screens._read(engine, _upright_png())
    assert seen == [0]


def test_the_detector_reads_with_the_lower_box_threshold(monkeypatch):
    """E94: on the user's photographed recipe the first line of step 2 (a large
    "2" in front of it) fell under RapidOCR's default 0.5 and was never read."""
    import sys
    import types

    from guppi.services import screens

    calls = []

    class FakeRapidOCR:
        def __init__(self, **kwargs):
            pass

        def __call__(self, png, **kwargs):
            calls.append(kwargs)
            return [], None

    monkeypatch.setitem(sys.modules, "rapidocr_onnxruntime", types.SimpleNamespace(RapidOCR=FakeRapidOCR))
    monkeypatch.setattr(screens, "_engine", None)
    monkeypatch.setattr(screens, "_fetch_model", lambda: (None, None))
    monkeypatch.setattr("guppi.services.ocr_npu.npu_present", lambda: False)

    engine, _ = screens._recognizer()
    engine(b"png")
    assert calls == [{"box_thresh": screens.BOX_THRESH}]
    assert screens.BOX_THRESH == 0.3
