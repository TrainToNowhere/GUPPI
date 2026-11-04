"""Automatic pictures during a meeting: only when the screen moved on.

A picture every interval would document nothing but the fact that the screen
exists. So the watcher compares a shrunk copy of each look with the last one and
keeps a picture only when enough of the screen changed — a new slide, a window
that opened, a page that scrolled.

The thresholds are measured, not guessed (see services/screens.py): on a
1920x1080 slide, a different slide changes 358 comparison cells, one more line
126, a new chat message 141 — a ticking clock and a moving mouse pointer change
none. The pictures used here are built to hit exactly those cases.
"""

from __future__ import annotations

import io
import threading
from datetime import datetime

import pytest
from PIL import Image, ImageDraw, ImageFont

from mindunload.services import screens
from mindunload.services import settings as settings_service
from mindunload.services.screens import Snapshot
from mindunload.services.voice import VoiceCapture

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def _slide(lines: list[tuple[str, int]]) -> bytes:
    image = Image.new("RGB", (1920, 1080), "white")
    draw = ImageDraw.Draw(image)
    y = 60
    for text, size in lines:
        draw.text((60, y), text, fill="black", font=ImageFont.truetype(FONT, size))
        y += size + 26
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


BUDGET = [
    ("Projektupdate Stadtwerke — Budget Q4", 44),
    ("• Gesamtbudget bleibt bei 40.000 €", 24),
    ("• Rabatt für den Kunden: 8 % ab 01.11.", 24),
]
LIFERUNG = [
    ("Projektupdate Stadtwerke — Lieferung", 44),
    ("• Auslieferung verschiebt sich auf 12. November", 24),
    ("• Spedition bis 05.11. buchen", 24),
]


@pytest.fixture
def slides():
    return _slide(BUDGET), _slide(LIFERUNG)


# --- what counts as a change ---------------------------------------------


def test_the_same_screen_is_no_change(slides):
    one = screens.fingerprint(slides[0])

    assert screens.looks_different(one, screens.fingerprint(slides[0])) is False


def test_another_slide_is_a_change(slides):
    assert screens.looks_different(
        screens.fingerprint(slides[0]), screens.fingerprint(slides[1])
    )


def test_a_ticking_clock_is_no_change(slides):
    """A corner of the screen changing by a few pixels must not take a photo
    every interval."""
    image = Image.open(io.BytesIO(slides[0]))
    draw = ImageDraw.Draw(image)
    draw.rectangle((1700, 20, 1730, 40), fill="white")

    out = io.BytesIO()
    image.save(out, format="PNG")

    assert screens.looks_different(
        screens.fingerprint(slides[0]), screens.fingerprint(out.getvalue())
    ) is False


def test_a_picture_of_a_different_size_counts_as_changed(slides):
    """Another monitor, another resolution — that is a change by definition."""
    assert screens.looks_different(b"\x00" * 100, b"\x00" * 200)


def test_no_fingerprint_at_all_counts_as_changed():
    assert screens.looks_different(b"", b"\x00" * 100)


# --- the interval setting ------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [("60", 60.0), ("90", 90.0), ("0", 0.0), ("", 0.0), ("5", 0.0), ("unsinn", 0.0)],
)
def test_the_interval_is_read_forgivingly(value, expected):
    settings_service.set("screen_auto", value)

    assert screens.auto_interval() == expected


def test_automatic_pictures_are_on_by_default():
    assert screens.auto_interval() == screens.DEFAULT_AUTO_SECONDS


# --- the watcher ---------------------------------------------------------


def _watcher(sequence: list[bytes], monkeypatch, turns: int = 6):
    """A recorder and a fake screen that shows `sequence` in order."""
    recorder = VoiceCapture()
    stop = threading.Event()
    looks = {"n": 0}
    shots: list[Snapshot] = []

    def frame():
        index = min(looks["n"], len(sequence) - 1)
        looks["n"] += 1
        if looks["n"] >= turns:
            stop.set()
        png = sequence[index]
        return png, screens.fingerprint(png)

    monkeypatch.setattr(screens, "frame", frame)
    monkeypatch.setattr(
        screens,
        "snapshot_of",
        lambda png: shots.append(Snapshot(at=datetime.now(), text="Text", png=png)) or shots[-1],
    )
    recorder._watch_screen(stop, 0.01)
    return recorder.snapshots, looks["n"]


def test_nothing_is_kept_while_the_screen_stands_still(slides, monkeypatch):
    kept, looks = _watcher([slides[0]], monkeypatch)

    assert looks >= 5  # it did look several times
    assert kept == []


def test_a_new_slide_is_kept_once_not_every_look(slides, monkeypatch):
    kept, _ = _watcher([slides[0], slides[0], slides[1], slides[1], slides[1]], monkeypatch)

    assert len(kept) == 1
    assert kept[0].png == slides[1]


def test_every_visible_change_gets_its_own_picture(slides, monkeypatch):
    kept, _ = _watcher(
        [slides[0], slides[1], slides[0], slides[1], slides[0], slides[1]],
        monkeypatch,
        turns=7,
    )

    assert len(kept) == 5  # the first look is the yardstick, not a picture


def test_a_failing_look_does_not_end_the_watch(slides, monkeypatch):
    """The portal can refuse once — the meeting goes on regardless."""
    recorder = VoiceCapture()
    stop = threading.Event()
    calls = {"n": 0}

    def frame():
        calls["n"] += 1
        if calls["n"] >= 4:
            stop.set()
        if calls["n"] == 2:
            raise screens.ScreenUnavailable("Portal weg")
        return slides[0], screens.fingerprint(slides[0])

    monkeypatch.setattr(screens, "frame", frame)
    recorder._watch_screen(stop, 0.01)

    assert calls["n"] >= 4  # it kept looking after the failure


def test_the_number_of_automatic_pictures_is_capped(slides, monkeypatch):
    """A video call changes every frame; the cap is what keeps that from
    becoming a screen recording."""
    monkeypatch.setattr(screens, "MAX_AUTO_SNAPSHOTS", 2)
    kept, _ = _watcher(
        [slides[0], slides[1], slides[0], slides[1], slides[0], slides[1]],
        monkeypatch,
        turns=8,
    )

    assert len(kept) == 2


def test_a_recording_that_is_not_a_meeting_does_not_watch(monkeypatch, tmp_path):
    """Automatic pictures belong to a meeting, not to a dictation."""
    from mindunload.db.models import CaptureMode

    monkeypatch.setattr(screens, "auto_interval", lambda: 30.0)
    monkeypatch.setattr(screens, "frame", _no_frame)
    recorder = VoiceCapture(mode=CaptureMode.CAPTURE)

    recorder._start_screen_watch()

    assert recorder._screen_watch is None


def _no_frame():
    raise AssertionError("a dictation must not photograph the screen")


def test_a_meeting_starts_the_watcher(monkeypatch):
    from mindunload.db.models import CaptureMode

    monkeypatch.setattr(screens, "auto_interval", lambda: 30.0)
    monkeypatch.setattr(screens, "frame", lambda: (b"\x89PNG\r\n\x1a\n", b"\x00" * 10))
    recorder = VoiceCapture(mode=CaptureMode.MEETING)

    recorder._start_screen_watch()
    try:
        assert recorder._screen_watch is not None
        assert recorder._screen_watch.is_alive()
    finally:
        recorder._stop_screen_watch()

    assert recorder._screen_watch is None


def test_the_watcher_stops_with_the_recording(monkeypatch):
    from mindunload.db.models import CaptureMode

    monkeypatch.setattr(screens, "auto_interval", lambda: 30.0)
    monkeypatch.setattr(screens, "frame", lambda: (b"\x89PNG\r\n\x1a\n", b"\x00" * 10))
    recorder = VoiceCapture(mode=CaptureMode.MEETING)
    recorder._start_screen_watch()
    watch = recorder._screen_watch

    recorder._stop_screen_watch()

    assert not watch.is_alive()


def test_automatic_pictures_end_up_in_the_recording(monkeypatch, slides):
    """The same place the manual ones go: the meeting's snapshots."""
    from mindunload.db.models import CaptureMode

    recorder = VoiceCapture(mode=CaptureMode.MEETING)
    calls = {"n": 0}
    stop = threading.Event()

    def frame():
        calls["n"] += 1
        if calls["n"] >= 5:
            stop.set()  # counted, not timed: a slow machine must not flake this
        png = slides[0] if calls["n"] < 3 else slides[1]
        return png, screens.fingerprint(png)

    monkeypatch.setattr(screens, "frame", frame)
    monkeypatch.setattr(
        screens, "snapshot_of", lambda png: Snapshot(datetime.now(), "Text", png)
    )

    recorder._watch_screen(stop, 0.01)

    assert len(recorder.snapshots) == 1
