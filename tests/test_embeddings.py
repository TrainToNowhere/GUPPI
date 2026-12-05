"""The embedding engine inside GUPPI, no server (journal E133)."""

from __future__ import annotations

import pytest

from guppi.services import embeddings


def test_without_the_model_nothing_is_available(tmp_path, monkeypatch):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    embeddings.reset()
    assert embeddings.available() is False
    assert embeddings.get() is None


def test_the_real_model_tells_related_from_unrelated(monkeypatch):
    from pathlib import Path

    real = Path.home() / ".local/share/GUPPI" / "embedding" / embeddings.MODEL_NAME
    if not (real / "onnx" / "model_int8.onnx").exists():
        pytest.skip("embedding model not downloaded (make embedding)")
    monkeypatch.setattr(embeddings, "model_dir", lambda: real)
    embeddings.reset()
    engine = embeddings.get()
    vectors = engine.embed([
        embeddings.QUERY_PREFIX + "Wann muss ich zum Zahnarzt?",
        "Der Zahnarzttermin ist am Dienstag um 9 Uhr.",
        "Rezept für Apfelkuchen mit Zimt",
    ])
    assert vectors.shape == (3, 1024)
    assert float(vectors[0] @ vectors[1]) > float(vectors[0] @ vectors[2])
    embeddings.reset()
