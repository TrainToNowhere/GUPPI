"""Migration 0020: the three model settings are emptied, the rest stays."""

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


def test_0020_empties_the_model_choices_and_keeps_the_other_settings(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0019")
    engine = sa.create_engine(url)
    stored = {
        "model_router": "",
        "model_standard": "colibri/qwen3.6-colibri",
        "model_quality": "colibri/qwen3.6-colibri",
        "colibri_base_url": "http://127.0.0.1:8000/v1",
        "openrouter_model": "some/cloud-model",
    }
    with engine.begin() as connection:
        for key, value in stored.items():
            connection.execute(sa.text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": key, "v": value})

    command.upgrade(cfg, "0020")
    with engine.connect() as connection:
        after = dict(connection.execute(sa.text("SELECT key, value FROM settings")).all())
    engine.dispose()
    assert after == {
        "model_router": "",
        "model_standard": "",
        "model_quality": "",
        "colibri_base_url": "http://127.0.0.1:8000/v1",
        "openrouter_model": "some/cloud-model",
    }
