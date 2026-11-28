"""Migration 0017: items.sync_archived_at, NULL for every row written before."""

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


def test_0017_adds_a_nullable_column_and_downgrade_removes_it(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0016")
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO items (id, type, title, done, tags, all_day, created_at, updated_at) "
                "VALUES (1, 'TASK', 't', 0, '[]', 0, '2026-11-18 09:00:00', '2026-11-18 09:00:00')"
            )
        )

    command.upgrade(cfg, "0017")
    with engine.connect() as connection:
        columns = {c["name"]: c for c in sa.inspect(connection).get_columns("items")}
        value = connection.execute(sa.text("SELECT sync_archived_at FROM items")).scalar_one()
    assert columns["sync_archived_at"]["nullable"] is True
    assert value is None

    command.downgrade(cfg, "0016")
    with engine.connect() as connection:
        columns = {c["name"] for c in sa.inspect(connection).get_columns("items")}
        rows = connection.execute(sa.text("SELECT count(*) FROM items")).scalar_one()
    engine.dispose()
    assert "sync_archived_at" not in columns
    assert rows == 1
