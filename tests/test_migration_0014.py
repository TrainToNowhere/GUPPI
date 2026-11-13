"""Migration 0014: the planner's columns on items and its two tables.

Run against a database brought to 0013 by hand, with a row written as it stood
before — existing entries must come out of the migration as plain entries,
belonging to no plan.
"""

from __future__ import annotations

from datetime import datetime

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from guppi import paths
from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.web import serializers


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(paths.PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_0014_adds_planner_columns_and_tables(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0013")
    engine = sa.create_engine(url)
    now = datetime(2026, 11, 13, 9, 0).isoformat(sep=" ")
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO items (id, type, title, tags, done, created_at, updated_at) "
                "VALUES (1, 'TASK', 'x', '[]', 0, :now, :now)"
            ),
            {"now": now},
        )

    command.upgrade(cfg, "0014")

    with engine.connect() as connection:
        row = connection.execute(
            sa.text("SELECT parent_id, start_at, plan_kind, is_milestone FROM items")
        ).one()
        tables = set(sa.inspect(connection).get_table_names())
    assert tuple(row) == (None, None, None, 0)
    assert {"plan_suggestions", "plan_drafts"} <= tables

    command.downgrade(cfg, "0013")
    with engine.connect() as connection:
        tables = set(sa.inspect(connection).get_table_names())
        columns = {column["name"] for column in sa.inspect(connection).get_columns("items")}
    engine.dispose()
    assert "plan_drafts" not in tables and "plan_suggestions" not in tables
    assert "parent_id" not in columns


def test_item_serializer_has_plan_fields():
    item = items_service.create(type=ItemType.TASK, title="x")
    data = serializers.item(item)
    assert data["parent_id"] is None
    assert data["start_at"] is None
    assert data["plan_kind"] is None
    assert data["is_milestone"] is False
