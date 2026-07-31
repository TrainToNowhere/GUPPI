"""How a notification announces itself: silent, spoken, or a short chime.

Every reminder and every briefing goes through `reminders.notify()`,
which calls `announce()` here. Three modes, and exactly one of them at a time —
speech and chime are two switches in the settings, but they share one stored
value, so switching one on switches the other off. Two voices talking over each
other is not a state the app should be able to reach.

Both outputs are local, and neither needs the network. Speech takes the best
engine the machine actually has, in this order:

1. **Piper** — a neural voice, and the only one here that does not sound like a
   machine. Needs a voice model in `<data dir>/piper/`; without one this tier
   is simply skipped, so nothing breaks on a machine that never got one.
2. **The system's own TTS command** — speech-dispatcher or espeak on Linux,
   `say` on macOS, SAPI through PowerShell on Windows. Formant synthesis:
   always there, always robotic.
3. **pyttsx3**, for machines with no TTS command at all.

The chime is synthesized here and written straight to the audio device via
sounddevice. No engine, no sound card, no audio session — all of it degrades to
a log line, exactly like desktop-notifier does.
"""

from __future__ import annotations

import logging
import re
import threading

from workplanner.services import settings

log = logging.getLogger(__name__)

SETTING_KEY = "notify_sound"

OFF = "off"
SPEECH = "speech"
CHIME = "chime"
MODES = (OFF, SPEECH, CHIME)

# A briefing is several paragraphs; speaking all of it would hold the floor for
# minutes. The notification is a pointer to the app, so it stays a headline.
MAX_SPOKEN_CHARS = 320

# Spoken text of that length takes well under half a minute; anything longer
# means the engine is wedged, not talking.
SPEECH_TIMEOUT_SECONDS = 60

# Piper voice models (`<name>.onnx` next to its `.json`) live here. The name
# carries the language, e.g. de_DE-thorsten-medium.onnx, which is how the voice
# for the app's language is picked.
PIPER_DIR_NAME = "piper"

# Loading a model costs about a second, synthesizing a notification about a
# tenth of one — so the voice is loaded once and kept.
_piper_voice = None
_piper_lock = threading.Lock()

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


def set_enabled(which: str, enabled: bool) -> None:
    """Flip one of the two switches. Turning one on turns the other off;
    turning the active one off leaves the app silent."""
    if which not in (SPEECH, CHIME):
        raise ValueError(f"unknown announcement channel: {which}")
    if enabled:
        set_mode(which)
    elif mode() == which:
        set_mode(OFF)


def announce(title: str, body: str = "") -> None:
    """Announce a notification in the configured way — never blocks, never raises.

    Speaking takes seconds and the chime tenths of one, and both are called
    from the app's async loops, so the work happens on its own thread.
    """
    current = mode()
    if current == OFF:
        return
    target = _speak if current == SPEECH else _chime
    threading.Thread(target=_guard, args=(target, title, body), daemon=True).start()


def preview(which: str) -> None:
    """Play one channel once, whatever is stored — the settings switches use
    it so turning one on is audible immediately, before saving."""
    if which not in (SPEECH, CHIME):
        return
    target = _speak if which == SPEECH else _chime
    threading.Thread(
        target=_guard, args=(target, _preview_text(), ""), daemon=True
    ).start()


def _preview_text() -> str:
    from workplanner.i18n import t

    return t("settings.sound.preview")


def _guard(target, title: str, body: str) -> None:
    try:
        target(title, body)
    except Exception:  # noqa: BLE001 — an announcement must never take the app down
        log.exception("announcing %r failed", title)


# --- outputs --------------------------------------------------------------


def spoken_text(title: str, body: str = "") -> str:
    """What the voice actually says: plain sentence, no Markdown, not endless."""
    parts = []
    for part in (title, body):
        # Markdown marks are not words; cleaned per part, so a heading does not
        # leave a gap in front of the sentence separator.
        clean = re.sub(r"\s+", " ", re.sub(r"[*_`#>\[\]]+", " ", part or "")).strip()
        if clean:
            parts.append(clean)
    text = ". ".join(parts)
    if len(text) > MAX_SPOKEN_CHARS:
        cut = text.rfind(" ", 0, MAX_SPOKEN_CHARS)
        text = text[: cut if cut > 0 else MAX_SPOKEN_CHARS].rstrip(" ,;:") + " …"
    return text


def system_speech_command(text: str, language: str) -> list[str] | None:
    """The first system TTS command available, ready to run — or None.

    Ordered by how likely it is to be there and to be configured: on a Linux
    desktop speech-dispatcher (`spd-say`) usually is, on macOS `say` always is,
    on Windows SAPI is reachable through PowerShell without installing
    anything. All of them speak locally.
    """
    import shutil

    if shutil.which("spd-say"):
        return ["spd-say", "--wait", "--language", language, text]
    for espeak in ("espeak-ng", "espeak"):
        if shutil.which(espeak):
            return [espeak, "-v", language, text]
    if shutil.which("say"):  # macOS
        return ["say", text]
    if shutil.which("powershell"):  # Windows, SAPI
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak("
            f"'{text.replace(chr(39), chr(39) * 2)}')"
        )
        return ["powershell", "-NoProfile", "-Command", script]
    return None


def piper_model_path(language: str):
    """The Piper voice for a language, or None if none is installed.

    Prefers a model whose name starts with the language ("de_"), falls back to
    whatever single voice is there — a user who put one model in the folder
    means that one, whatever it is called.
    """
    from workplanner import paths

    directory = paths.data_dir() / PIPER_DIR_NAME
    if not directory.is_dir():
        return None
    models = sorted(directory.glob("*.onnx"))
    for model in models:
        if model.name.lower().startswith(f"{language.lower()}_"):
            return model
    return models[0] if models else None


def _load_piper(model_path):
    global _piper_voice
    with _piper_lock:
        if _piper_voice is None or _piper_voice[0] != model_path:
            from piper import PiperVoice

            log.info("loading piper voice %s", model_path.name)
            _piper_voice = (model_path, PiperVoice.load(model_path))
        return _piper_voice[1]


def _speak_with_piper(text: str, language: str) -> bool:
    """Speak in the neural voice. False means "not available", which is the
    signal to fall through to the system voice — a missing model or a missing
    piper install is normal, not an error."""
    model_path = piper_model_path(language)
    if model_path is None:
        return False
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError:
        return False
    try:
        voice = _load_piper(model_path)
    except ImportError:
        return False

    chunks = list(voice.synthesize(text))
    if not chunks:
        return True  # the voice ran and had nothing to say; do not speak twice
    audio = np.concatenate([chunk.audio_float_array for chunk in chunks])
    sd.play(audio, chunks[0].sample_rate, blocking=True)
    return True


def _speak(title: str, body: str) -> None:
    text = spoken_text(title, body)
    if not text:
        return
    from workplanner.i18n import get_language

    language = get_language()
    if _speak_with_piper(text, language):
        return

    command = system_speech_command(text, language)
    if command is not None:
        import subprocess

        log.debug("speaking through %s", command[0])
        # Never hang the thread on a wedged speech daemon; the announcement is
        # over long before this.
        subprocess.run(command, timeout=SPEECH_TIMEOUT_SECONDS, check=False)
        return
    _speak_with_pyttsx3(text)


def _speak_with_pyttsx3(text: str) -> None:
    """Fallback for machines without a TTS command of their own."""
    try:
        import pyttsx3
    except ImportError:
        log.warning(
            "no speech engine found — install speech-dispatcher or espeak, "
            'or the extras (pip install -e ".[extras]"); not speaking: %s',
            text,
        )
        return
    # A fresh engine per announcement: pyttsx3's runAndWait() is not re-entrant,
    # and a long-lived engine that has once been left in a bad state stays mute
    # for the rest of the session.
    engine = pyttsx3.init()
    try:
        engine.say(text)
        engine.runAndWait()
    finally:
        engine.stop()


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
    sd.play(chime_samples(), SAMPLE_RATE, blocking=True)
