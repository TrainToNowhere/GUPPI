"""Key-value settings backed by the settings table, with typed defaults."""

from __future__ import annotations

from workplanner.db.engine import session
from workplanner.db.models import Setting

DEFAULTS: dict[str, str] = {
    "language": "de",
    "ollama_base_url": "http://localhost:11434",
    # Stage 1 of the parse pipeline is a 3-bool classification (§5) — a small
    # model is enough and, unlike the 8B, fits on a 4 GB GPU. Empty means
    # "use the standard model", so an unpulled model can never break capture.
    "model_router": "",
    "model_standard": "qwen3:8b",
    "model_quality": "qwen3:14b",
    "briefing_time": "08:30",
    "voice_enabled": "false",
    "voice_hotkey": "<ctrl>+<alt>+space",
    "whisper_model": "small",
}


def get_bool(key: str) -> bool:
    return (get(key) or "").strip().lower() == "true"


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
