"""How a notification announces itself: silent, or a short chime.

Every reminder goes through `reminders.notify()`, which calls `announce()`
here. Reading notifications aloud is gone (#1729, the user 2026-12-09); a
stored "speech" from before reads as silence.

The chime is synthesized here and written straight to the audio device via
sounddevice. No sound card, no audio session — it degrades to a log line,
exactly like desktop-notifier does.
"""

from __future__ import annotations

import logging
import threading

from guppi.services import settings

log = logging.getLogger(__name__)

SETTING_KEY = "notify_sound"

OFF = "off"
CHIME = "chime"
MODES = (OFF, CHIME)

# `sounddevice.play` plays through one global stream; a second call stops and
# closes the first one's mid-play, and PortAudio aborts the process (two
# reminders due at the same minute, crash.log 2026-12-02). One sound at a time.
_playback_lock = threading.Lock()

# A little bell struck twice, then left to ring out — about two seconds all
# told. The bell character comes from the partials: a struck bell is not a
# sine, its overtones sit at non-integer ratios and die away faster than the
# fundamental, which is what makes it read as metal rather than as a beep.
CHIME_FREQUENCY_HZ = 1318.5  # E6, small-bell territory
CHIME_PARTIALS = ((1.0, 1.00, 0.45), (2.76, 0.45, 0.24), (5.40, 0.20, 0.14))  # ratio, gain, decay s
CHIME_STRIKES = (0.0, 0.55)  # a second strike a beat after the first
CHIME_SECONDS = 2.0
CHIME_ATTACK_SECONDS = 0.004  # the strike itself; without it the speaker clicks
CHIME_VOLUME = 0.25
SAMPLE_RATE = 44100


def mode() -> str:
    value = (settings.get(SETTING_KEY) or OFF).strip()
    return value if value in MODES else OFF


def set_mode(value: str) -> None:
    """Store the announcement mode. Anything unknown means silence."""
    settings.set(SETTING_KEY, value if value in MODES else OFF)


def announce(title: str, body: str = "") -> None:
    """Announce a notification in the configured way — never blocks, never raises.

    Called from the app's async loops, so the chime plays on its own thread.
    """
    if mode() == OFF:
        return
    threading.Thread(target=_guard, args=(_chime, title, body), daemon=True).start()


def _guard(target, title: str, body: str) -> None:
    try:
        target(title, body)
    except Exception:  # noqa: BLE001 — an announcement must never take the app down
        log.exception("announcing %r failed", title)


# --- outputs --------------------------------------------------------------


def chime_samples():
    """The bell as a mono float32 array: two strikes ringing out over two
    seconds, each one a stack of partials under its own decay."""
    import numpy as np

    total = int(SAMPLE_RATE * CHIME_SECONDS)
    time = np.arange(total) / SAMPLE_RATE
    signal = np.zeros(total)

    for strike in CHIME_STRIKES:
        offset = int(SAMPLE_RATE * strike)
        span = time[: total - offset]
        strike_signal = np.zeros(total - offset)
        for ratio, gain, decay in CHIME_PARTIALS:
            strike_signal += (
                gain * np.sin(2 * np.pi * CHIME_FREQUENCY_HZ * ratio * span) * np.exp(-span / decay)
            )
        # The strike is nearly instant but not a step: a few milliseconds of
        # ramp keep the transient out of the speaker.
        attack = int(SAMPLE_RATE * CHIME_ATTACK_SECONDS)
        strike_signal[:attack] *= np.linspace(0.0, 1.0, attack)
        signal[offset:] += strike_signal

    peak = np.abs(signal).max()
    if peak:
        signal = signal / peak * CHIME_VOLUME
    # The tail is already near zero; the last milliseconds are forced there so
    # the buffer cannot end on a step either.
    release = int(SAMPLE_RATE * 0.02)
    signal[-release:] *= np.linspace(1.0, 0.0, release)
    return signal.astype("float32")


def _chime(title: str, body: str) -> None:
    try:
        import sounddevice as sd
    except ImportError:
        log.info("sounddevice not installed; not chiming: %s", title)
        return
    with _playback_lock:
        sd.play(chime_samples(), SAMPLE_RATE, blocking=True)
