"""Migration 0016: inference_log.cost_usd, NULL for every row written before."""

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


def test_0016_adds_a_nullable_cost_column_and_downgrade_removes_it(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0015")
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            sa.text(
                "INSERT INTO inference_log (id, feature, model, duration_ms, validation_retries, created_at) "
                "VALUES (1, 'chat', 'm', 5, 0, '2026-11-18 09:00:00')"
            )
        )

    command.upgrade(cfg, "0016")
    with engine.connect() as connection:
        columns = {c["name"]: c for c in sa.inspect(connection).get_columns("inference_log")}
        cost = connection.execute(sa.text("SELECT cost_usd FROM inference_log")).scalar_one()
    assert columns["cost_usd"]["nullable"] is True
    assert cost is None

    command.downgrade(cfg, "0015")
    with engine.connect() as connection:
        columns = {c["name"] for c in sa.inspect(connection).get_columns("inference_log")}
        rows = connection.execute(sa.text("SELECT count(*) FROM inference_log")).scalar_one()
    engine.dispose()
    assert "cost_usd" not in columns
    assert rows == 1
