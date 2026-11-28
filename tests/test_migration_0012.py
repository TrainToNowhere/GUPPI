"""Migration 0012: free-text categories become tags, the general ones stay.

Run against a database brought to 0011 by hand, with rows written as they
stood before — the migration must not depend on what the app writes today.
"""

from __future__ import annotations

import json
from datetime import datetime

import sqlalchemy as sa
from alembic import command
from alembic.config import Config

from guppi import paths

ROWS = [
    # (type, category, tags, archived) before → (category, tags) after
    (("TASK", "Gesundheit", ["arzt"], False), ("Gesundheit", ["arzt"])),
    (("TASK", "gesundheit", ["arzt"], False), ("Gesundheit", ["arzt"])),  # on the list by slug: its spelling
    (("NOTE", "Allgemein", ["x"], False), (None, ["x"])),  # the old placeholder names no topic
    (("NOTE", "General", ["x"], False), (None, ["x"])),
    (("IDEA", "Ein sehr langer Kategoriename der weit über vierzig Zeichen hinausgeht", [], False),
     (None, ["ein-sehr-langer-kategoriename-der-weit-ü"])),  # a tag is at most 40 characters
    (("NOTE", "Wiki", ["physik"], False), (None, ["physik"])),
    (("TASK", "Aufgabe", [], False), (None, [])),
    (("IDEA", "Steuerreform", ["steuer"], False), (None, ["steuer", "steuerreform"])),
    (("NOTE", "Musik-KI", ["musik-ki"], False), (None, ["musik-ki"])),
    (("GOAL", "Refinement Trinity", ["Retro"], False), (None, ["Retro", "refinement-trinity"])),
    (("TASK", "MindUnload", ["a"], True), (None, ["a", "mindunload"])),
    (("SHOPPING_ITEM", "Edeka", ["milch"], False), ("Edeka", ["milch"])),
    (("APPOINTMENT", "Kalender", [], False), ("Kalender", [])),
    (("TASK", None, ["a"], False), (None, ["a"])),
]


def _config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(paths.PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    return cfg


def test_old_categories_move_into_the_tags(tmp_path):
    url = f"sqlite:///{tmp_path}/migrate.db"
    cfg = _config(url)
    command.upgrade(cfg, "0011")
    engine = sa.create_engine(url)
    now = datetime(2026, 11, 10, 9, 0).isoformat(sep=" ")
    with engine.begin() as connection:
        for index, ((kind, category, tags, archived), _) in enumerate(ROWS, 1):
            connection.execute(
                sa.text(
                    "INSERT INTO items (id, type, title, category, tags, done, archived_at, sync_hash, "
                    "created_at, updated_at) "
                    "VALUES (:id, :type, :title, :category, :tags, 0, :archived, 'h', :now, :now)"
                ),
                {
                    "id": index,
                    "type": kind,
                    "title": f"row {index}",
                    "category": category,
                    "tags": json.dumps(tags),
                    "archived": now if archived else None,
                    "now": now,
                },
            )

    command.upgrade(cfg, "0012")

    with engine.connect() as connection:
        found = {
            row.id: (row.category, json.loads(row.tags), row.sync_hash)
            for row in connection.execute(sa.text("SELECT id, category, tags, sync_hash FROM items"))
        }
    engine.dispose()
    for index, (_, (category, tags)) in enumerate(ROWS, 1):
        assert found[index] == (category, tags, "h"), ROWS[index - 1]
