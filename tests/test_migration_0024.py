"""Migration 0024: plan drafts may ask the cloud, a suggestion may be a shop's errand — existing rows keep working."""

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


def test_0024_adds_the_columns_with_safe_values_and_goes_back(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0023")
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        connection.execute(sa.text(
            "INSERT INTO items (id, type, title, tags, done, created_at, updated_at) "
            "VALUES (1, 'GOAL', 'Plan', '[]', 0, '2026-12-09', '2026-12-09'), "
            "(2, 'TASK', 'Schritt', '[]', 0, '2026-12-09', '2026-12-09')"))
        connection.execute(sa.text(
            "INSERT INTO plan_drafts (id, plan_id, status, attempts, created_at) VALUES (1, 1, 'DONE', 1, '2026-12-09')"))
        connection.execute(sa.text(
            "INSERT INTO plan_suggestions (id, plan_id, source_item_id, title, is_milestone, position, created_at) "
            "VALUES (1, 1, 2, 'Schritt', 0, 0, '2026-12-09')"))

    command.upgrade(cfg, "0024")
    with engine.connect() as connection:
        assert connection.execute(sa.text("SELECT use_cloud FROM plan_drafts")).scalar() in (0, False)
        assert connection.execute(sa.text("SELECT shopping_list FROM plan_suggestions")).scalar() is None

    command.downgrade(cfg, "0023")
    with engine.connect() as connection:
        columns = [row[1] for row in connection.execute(sa.text("PRAGMA table_info(plan_drafts)"))]
    engine.dispose()
    assert "use_cloud" not in columns
