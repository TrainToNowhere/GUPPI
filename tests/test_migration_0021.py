"""Migration 0021: the settings rows of removed features go, the rest stays."""

from __future__ import annotations

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from guppi import paths


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(paths.PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_0021_drops_the_dead_settings_and_keeps_the_live_ones(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0020")
    engine = sa.create_engine(url)
    dead = ["briefing_time", "briefing_last_date", "cleanup_last_date", "num_ctx", "voice_enabled", "voice_hotkey"]
    live = {"chat_seen_ASK": "41", "colibri_base_url": "http://127.0.0.1:8000/v1", "language": "de"}
    with engine.begin() as connection:
        for key, value in {**{key: "x" for key in dead}, **live}.items():
            connection.execute(sa.text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": key, "v": value})

    command.upgrade(cfg, "0021")
    with engine.connect() as connection:
        after = dict(connection.execute(sa.text("SELECT key, value FROM settings")).all())
    engine.dispose()
    assert after == live
