"""Key-value settings backed by the settings table, with typed defaults."""

from __future__ import annotations

from mindunload.db.engine import session
from mindunload.db.models import Setting

# What a fresh install is set up with — the Makefile and the README pull
# exactly these. Kept as names so the fallbacks elsewhere cannot drift away
# from the default the setup actually installs.
DEFAULT_MODEL = "qwen3.5:4b"
DEFAULT_QUALITY_MODEL = "qwen3:14b"

DEFAULTS: dict[str, str] = {
    "language": "de",
    "ollama_base_url": "http://localhost:11434",
    # Stage 1 of the parse pipeline is a 3-bool classification (§5) — a small
    # model is enough and, unlike the 8B, fits on a 4 GB GPU. Empty means
    # "use the standard model", so an unpulled model can never break capture.
    "model_router": "",
    "model_standard": DEFAULT_MODEL,
    "model_quality": DEFAULT_QUALITY_MODEL,
    "briefing_time": "08:30",
    # Recording devices, by name (see services/voice.py). Empty microphone =
    # the system default; empty system sound = a meeting records the microphone
    # only, which is what a machine without a loopback source can do.
    "audio_input_device": "",
    "system_audio_device": "",
    # Minutes before an entry is due at which it is announced; several are
    # allowed, see services/reminders.py.
    "reminder_leads": "15, 0",
}


def get(key: str) -> str | None:
    with session() as s:
        row = s.get(Setting, key)
        if row is not None and row.value is not None:
            return row.value
    return DEFAULTS.get(key)


def set(key: str, value: str | None) -> None:
    with session() as s:
        row = s.get(Setting, key)
        if row is None:
            s.add(Setting(key=key, value=value))
        else:
            row.value = value


def all_with_defaults() -> dict[str, str | None]:
    values: dict[str, str | None] = dict(DEFAULTS)
    with session() as s:
        for row in s.query(Setting).all():
            values[row.key] = row.value
    return values
