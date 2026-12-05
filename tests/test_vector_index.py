"""The vector index next to the database (journal E133)."""

from __future__ import annotations

import pytest
from fake_embedder import FakeEmbedder

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import vector_index


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    vector_index.forget()
    yield tmp_path
    vector_index.forget()


def test_new_entries_are_embedded_and_found():
    engine = FakeEmbedder()
    zug = items_service.create(type=ItemType.NOTE, title="Projekt Zugspitze", notes="Budget 48000 Euro")
    items_service.create(type=ItemType.NOTE, title="Apfelkuchen", notes="Zimt und Streusel")
    assert not vector_index.ready()
    assert vector_index.refresh(embedder=engine) == 2
    assert vector_index.ready()
    (best, score, passage) = vector_index.search("Wie hoch ist das Budget der Zugspitze?", embedder=engine)[0]
    assert best == zug.id and "48000" in passage


def test_only_changed_entries_are_embedded_again():
    engine = FakeEmbedder()
    note = items_service.create(type=ItemType.NOTE, title="Notiz", notes="alt")
    items_service.create(type=ItemType.NOTE, title="Andere", notes="bleibt")
    vector_index.refresh(embedder=engine)
    before = engine.calls
    assert vector_index.refresh(embedder=engine) == 0 and engine.calls == before
    items_service.update(note.id, notes="neu geschrieben")
    assert vector_index.refresh(embedder=engine) == 1


def test_archived_entries_leave_the_index():
    engine = FakeEmbedder()
    gone = items_service.create(type=ItemType.NOTE, title="Weg damit", notes="Zugspitze")
    vector_index.refresh(embedder=engine)
    items_service.archive(gone.id)
    vector_index.refresh(embedder=engine)
    assert all(hit[0] != gone.id for hit in vector_index.search("Zugspitze", embedder=engine))


def test_a_limit_builds_in_steps_and_ready_waits_for_the_last():
    engine = FakeEmbedder()
    for n in range(5):
        items_service.create(type=ItemType.NOTE, title=f"Notiz {n}", notes="text")
    assert vector_index.refresh(limit=2, embedder=engine) == 2
    assert not vector_index.ready()
    vector_index.refresh(limit=2, embedder=engine)
    vector_index.refresh(limit=2, embedder=engine)
    assert vector_index.ready()


def test_a_broken_index_file_is_rebuilt(data_dir):
    engine = FakeEmbedder()
    items_service.create(type=ItemType.NOTE, title="Notiz", notes="text")
    vector_index.refresh(embedder=engine)
    vector_index.forget()
    (data_dir / vector_index.META_FILE).write_text("{kaputt", encoding="utf-8")
    assert vector_index.refresh(embedder=engine) == 1


def test_without_an_engine_nothing_happens():
    items_service.create(type=ItemType.NOTE, title="Notiz", notes="text")
    assert vector_index.refresh(embedder=None) == 0
    assert vector_index.search("Notiz", embedder=None) == []


def test_another_model_builds_the_index_again():
    """Review of 1636: vectors of two models are not comparable — a changed model setting broke every refresh
    (other dimension) or mixed two spaces silently."""
    items_service.create(ItemType.NOTE, "Rezept", notes="Linsensuppe")
    first = FakeEmbedder()
    first.name = "model-a"
    vector_index.refresh(embedder=first)

    second = FakeEmbedder()
    second.name = "model-b"
    assert vector_index.refresh(embedder=second) == 1
    assert second.calls == 1
