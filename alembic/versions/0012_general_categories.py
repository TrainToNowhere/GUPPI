"""file tasks, ideas, goals and notes under the general category list

Revision ID: 0012
Revises: 0011
Create Date: 2026-11-10

Until now the model named a category freely, and the lists ended up with some
two hundred of them, most used once or twice. These four types are now filed
under a short list of general areas (services/taxonomy.categories) or under none
("Unsortiert"); the finer topic lives in the tags. So an old category that is on
the list stays, one that only names the kind of entry ("Wiki", "Aufgabe") goes,
and every other one moves into the tags — nothing a filter could find is lost —
and leaves the entry unsorted for the user to file.

Shopping items keep their list name and appointments their category
("Kalender" marks the calendar subscription): both are left alone.

Self-contained on purpose: the list and the slug rule are copied here, because a
migration has to do the same thing in a year as today, whatever the app's code
looks like then.
"""
from __future__ import annotations

import json
import re

from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

CATEGORISED_TYPES = ("TASK", "IDEA", "GOAL", "NOTE")

# The default lists of both interface languages (i18n: taxonomy.categories.default).
DEFAULT_CATEGORIES = (
    "Arbeit", "Software & IT", "KI", "Gesundheit", "Wissen", "Politik & Gesellschaft",
    "Finanzen & Recht", "Haushalt & Wohnen", "Freizeit", "Persönliches",
    "Work", "AI", "Health", "Knowledge", "Politics & Society", "Finance & Law",
    "Home & Household", "Leisure", "Personal",
)

# Categories that name the kind of entry or where it was filed, not a topic.
# As tags they would separate nothing ("wiki" on every note), so they go.
# "Allgemein"/"General" was the app's own placeholder for "nobody said".
NO_TOPIC = {
    "wiki", "aufgabe", "termine", "terminplanung", "organizer", "checkliste", "gutes", "allgemein", "general",
}
# services/taxonomy.MAX_TAG_LENGTH as of this revision.
MAX_TAG_LENGTH = 40

_CLEAN = re.compile(r"[^\w\s+-]")


def _slug(value: str) -> str:
    """services/taxonomy.slug as of this revision."""
    text = _CLEAN.sub(" ", (value or "").strip().lstrip("#"))
    return re.sub(r"\s+", "-", " ".join(text.split()).casefold()).strip("-")


_LISTED = {_slug(name): name for name in DEFAULT_CATEGORIES}


def _tags(raw) -> list[str]:
    if raw is None:
        return []
    value = json.loads(raw) if isinstance(raw, str) else raw
    return [str(tag) for tag in value] if isinstance(value, list) else []


def upgrade() -> None:
    connection = op.get_bind()
    items = sa.table(
        "items",
        sa.column("id", sa.Integer),
        sa.column("type", sa.String),
        sa.column("category", sa.String),
        sa.column("tags", sa.JSON),
    )
    rows = connection.execute(
        sa.select(items.c.id, items.c.category, items.c.tags).where(
            items.c.type.in_(CATEGORISED_TYPES), items.c.category.is_not(None)
        )
    ).all()
    for row in rows:
        wanted = _slug(row.category)
        if not wanted:
            category, tags = None, _tags(row.tags)
        elif wanted in _LISTED:
            if row.category == _LISTED[wanted]:
                continue  # already one of the general areas
            # The same area in another spelling would form a group of its own.
            category, tags = _LISTED[wanted], _tags(row.tags)
        elif wanted in NO_TOPIC:
            category, tags = None, _tags(row.tags)
        else:
            tags = _tags(row.tags)
            tag = wanted[:MAX_TAG_LENGTH].strip("-")
            if tag not in {_slug(existing) for existing in tags}:
                tags.append(tag)
            category = None
        connection.execute(
            items.update().where(items.c.id == row.id).values(category=category, tags=tags)
        )


def downgrade() -> None:
    # Not reversible: once a category has become one tag among others, nothing
    # says which tag it was. The schema is unchanged, so there is nothing to undo.
    pass
