"""Migration 0023: the one calendar subscription becomes the first of a list, its appointments keep their place."""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from guppi import paths


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(paths.PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def _prepare(tmp_path, settings: dict[str, str]):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0022")
    engine = sa.create_engine(url)
    with engine.begin() as connection:
        for key, value in settings.items():
            connection.execute(sa.text("INSERT INTO settings (key, value) VALUES (:k, :v)"), {"k": key, "v": value})
        for number, (source, external_id) in enumerate(
            [("ics", "serie-1@2026-11-03"), ("jira", "PROJ-1"), (None, None)], start=1
        ):
            connection.execute(
                sa.text(
                    "INSERT INTO items (id, type, title, tags, done, created_at, updated_at, external_source, "
                    "external_id) VALUES (:id, 'APPOINTMENT', 'x', '[]', 0, :now, :now, :source, :external)"
                ),
                {"id": number, "now": "2026-12-09 10:00:00", "source": source, "external": external_id},
            )
    command.upgrade(cfg, "0023")
    with engine.connect() as connection:
        stored = dict(connection.execute(sa.text("SELECT key, value FROM settings")).all())
        ids = [row[0] for row in connection.execute(sa.text("SELECT external_id FROM items ORDER BY id")).all()]
    engine.dispose()
    return stored, ids


def test_0023_carries_the_subscription_and_its_appointments_over(tmp_path):
    stored, ids = _prepare(
        tmp_path, {"ics_url": " https://example.org/cal.ics ", "ics_category": "Arbeit", "language": "de"}
    )

    assert json.loads(stored.pop("ics_subscriptions")) == [
        {"id": "1", "url": "https://example.org/cal.ics", "category": "Arbeit"}
    ]
    assert stored == {"language": "de"}
    assert ids == ["1/serie-1@2026-11-03", "PROJ-1", None]  # Jira and local entries untouched


def test_0023_without_an_address_carries_nothing(tmp_path):
    stored, ids = _prepare(tmp_path, {"ics_url": "", "ics_category": "Arbeit", "language": "de"})

    assert stored == {"language": "de"}
    assert ids == ["serie-1@2026-11-03", "PROJ-1", None]


def test_0023_downgrade_gives_back_the_first_subscription(tmp_path):
    _prepare(tmp_path, {"ics_url": "https://example.org/cal.ics", "ics_category": "Arbeit"})
    url = f"sqlite:///{tmp_path}/migrate.db"

    command.downgrade(_config(url), "0022")

    engine = sa.create_engine(url)
    with engine.connect() as connection:
        stored = dict(connection.execute(sa.text("SELECT key, value FROM settings")).all())
        ids = [row[0] for row in connection.execute(sa.text("SELECT external_id FROM items ORDER BY id")).all()]
    engine.dispose()
    assert stored == {"ics_url": "https://example.org/cal.ics", "ics_category": "Arbeit"}
    assert ids == ["serie-1@2026-11-03", "PROJ-1", None]
