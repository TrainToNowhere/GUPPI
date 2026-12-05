"""Chunks of an entry for the vector index (journal E131–E133)."""

from __future__ import annotations

from types import SimpleNamespace

from guppi.db.models import ItemType
from guppi.services import chunking


def _item(notes="", title="Wiki", external=None, kind=ItemType.NOTE):
    return SimpleNamespace(type=kind, title=title, notes=notes, category="Arbeit", tags=["projekt"],
                           external_source=external, due_at=None)


def test_a_short_entry_is_one_chunk_with_its_head():
    (only,) = chunking.chunks(_item("Kurzer Text."))
    assert only.startswith("Wiki (NOTE; Arbeit; projekt)") and "Kurzer Text." in only


def test_paragraphs_stay_under_their_heading():
    notes = "# Budget\n\nDas Budget beträgt 48000 Euro.\n\n# Termine\n\nStart im März."
    parts = chunking.chunks(_item(notes))
    assert len(parts) == 2
    assert "Budget" in parts[0] and "48000" in parts[0] and "März" not in parts[0]
    assert "Termine" in parts[1] and "März" in parts[1]


def test_paragraphs_are_packed_up_to_the_chunk_size():
    notes = "\n\n".join(f"Absatz {n} " + "wort " * 30 for n in range(20))
    parts = chunking.chunks(_item(notes))
    assert 1 < len(parts) < 20
    assert all(len(part) <= chunking.CHUNK + 100 for part in parts)


def test_a_long_paragraph_is_cut_with_overlap():
    parts = chunking.chunks(_item("x" * 3000))
    assert len(parts) >= 3


def test_a_mirror_is_its_title_and_time_only():
    from datetime import datetime

    mirror = _item("Microsoft Teams-Besprechung " * 40, title="Jour fixe", external="ics", kind=ItemType.APPOINTMENT)
    mirror.due_at = datetime(2026, 12, 2, 10, 0)
    (only,) = chunking.chunks(mirror)
    assert "Jour fixe" in only and "2026-12-02 10:00" in only and "Teams" not in only
