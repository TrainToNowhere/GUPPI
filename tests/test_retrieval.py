"""Words and meaning together: BM25 + vectors by rank fusion (journal E132–E133)."""

from __future__ import annotations

import pytest
from fake_embedder import FakeEmbedder

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import retrieval, vector_index


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    vector_index.forget()
    yield
    vector_index.forget()


def test_fusion_rewards_what_both_rank_high():
    assert retrieval.fuse([1, 2, 3], [3, 1, 4])[:2] == [1, 3]


def test_bm25_ranks_the_entry_that_names_the_words():
    zug = items_service.create(type=ItemType.NOTE, title="Projekt Zugspitze", notes="Budget 48000")
    items_service.create(type=ItemType.NOTE, title="Kuchen", notes="Zimt")
    assert retrieval.bm25_ranking("Budget Zugspitze", items_service.list_active())[0] == zug.id


def test_search_returns_entries_with_their_best_passage():
    engine = FakeEmbedder()
    zug = items_service.create(type=ItemType.NOTE, title="Projekt Zugspitze",
                               notes="# Budget\n\n48000 Euro\n\n# Team\n\nAnna und Ben")
    items_service.create(type=ItemType.NOTE, title="Kuchen", notes="Zimt")
    vector_index.refresh(embedder=engine)
    hits = retrieval.search("Wie hoch ist das Budget der Zugspitze?", embedder=engine)
    assert hits[0].item_id == zug.id
    assert "48000" in hits[0].passage


def test_without_the_index_search_is_empty():
    items_service.create(type=ItemType.NOTE, title="Notiz", notes="text")
    assert retrieval.search("Notiz", embedder=None) == []


def test_close_hits_are_near_the_best_meaning_or_the_best_by_words():
    # E165, the user's own question: one note at 0.58, eleven strangers at 0.43–0.51.
    scores = {1: 0.58, 2: 0.51, 3: 0.55, 4: 0.43}
    assert retrieval.close_hits(scores, by_words=[4, 2]) == {1, 3, 4}


def test_search_marks_which_hits_are_close():
    engine = FakeEmbedder()
    zug = items_service.create(type=ItemType.NOTE, title="Projekt Zugspitze", notes="Budget 48000 Euro")
    items_service.create(type=ItemType.NOTE, title="Kuchen", notes="Zimt")
    vector_index.refresh(embedder=engine)
    hits = retrieval.search("Budget der Zugspitze", embedder=engine)
    assert hits[0].item_id == zug.id and hits[0].close
