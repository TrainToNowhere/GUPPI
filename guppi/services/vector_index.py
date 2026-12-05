"""The vector index of the entries, next to the database (journal E133).

Every unarchived entry is cut into passages (services/chunking.py) and each
passage embedded (services/embeddings.py). The index is two files in the data
folder — no table, no migration: it holds nothing the database does not, and
can be rebuilt at any time. An entry is embedded again only when its passages
changed (a hash of them); archived and deleted entries leave.

The first build of a thousand entries takes minutes on the CPU, so `refresh`
works in steps (`limit`) and `ready()` stays False until nothing is left to do —
until then Ask keeps its old way.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading

import numpy as np
from sqlalchemy import select

from guppi import paths
from guppi.db.engine import session
from guppi.db.models import Item
from guppi.services import chunking, embeddings

log = logging.getLogger(__name__)

VECTOR_FILE = "vector_index.npz"
META_FILE = "vector_index.json"

_lock = threading.Lock()
_cache: dict | None = None  # {"items": {id: {"hash", "texts"}}, "owners": array, "vectors": array, "complete": bool}


def forget() -> None:
    """Drop the in-memory copy (tests; the files stay)."""
    global _cache
    with _lock:
        _cache = None


def _empty() -> dict:
    return {"items": {}, "owners": np.zeros(0, dtype=np.int64),
            "vectors": np.zeros((0, 0), dtype=np.float32), "complete": False, "model": None}


def _load() -> dict:
    global _cache
    if _cache is not None:
        return _cache
    meta_path, vector_path = paths.data_dir() / META_FILE, paths.data_dir() / VECTOR_FILE
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        arrays = np.load(vector_path)
        _cache = {"items": {int(k): v for k, v in meta["items"].items()}, "owners": arrays["owners"],
                  "vectors": arrays["vectors"], "complete": bool(meta.get("complete")), "model": meta.get("model")}
        if len(_cache["owners"]) != len(_cache["vectors"]):
            raise ValueError("owners and vectors differ in length")
    except FileNotFoundError:
        _cache = _empty()
    except (OSError, ValueError, KeyError, TypeError):
        log.warning("vector index unreadable, building it again")
        _cache = _empty()
    return _cache


def _save(index: dict) -> None:
    directory = paths.data_dir()
    directory.mkdir(parents=True, exist_ok=True)
    temporary = directory / (VECTOR_FILE + ".tmp.npz")
    np.savez(temporary, owners=index["owners"], vectors=index["vectors"])
    temporary.replace(directory / VECTOR_FILE)
    meta = {"items": {str(k): v for k, v in index["items"].items()}, "complete": index["complete"],
            "model": index.get("model")}
    (directory / (META_FILE + ".tmp")).write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (directory / (META_FILE + ".tmp")).replace(directory / META_FILE)


def _unarchived() -> list[Item]:
    """Every unarchived entry: what the word half of the search ranks (services/retrieval.py)."""
    with session() as s:
        return list(s.scalars(select(Item).where(Item.archived_at.is_(None))).all())


def _to_embed() -> list[Item]:
    """The entries the index holds: the unarchived ones, on the phone only those made since the switch-on. The older
    ones stay findable by their words — only the index leaves them out."""
    query = select(Item).where(Item.archived_at.is_(None))
    since = embeddings.since()
    if since is not None:
        query = query.where(Item.created_at >= since)
    with session() as s:
        return list(s.scalars(query).all())


def _hash(texts: list[str]) -> str:
    return hashlib.sha256("\x1e".join(texts).encode("utf-8")).hexdigest()


def refresh(limit: int | None = None, embedder=None) -> int:
    """Bring the index up to the database; returns how many entries were embedded."""
    global _cache
    if embedder is None:
        return 0
    current = {item.id: chunking.chunks(item) for item in _to_embed()}
    model = getattr(embedder, "name", None)
    with _lock:
        index = _load()
        if index.get("model") is not None and model is not None and index["model"] != model:
            # Vectors of two models are not comparable: a changed model setting starts the index over.
            log.info("vector index: model %s replaces %s, building again", model, index["model"])
            _cache = index = _empty()
        stale = [item_id for item_id, texts in current.items()
                 if index["items"].get(item_id, {}).get("hash") != _hash(texts)]
        gone = [item_id for item_id in index["items"] if item_id not in current]
    todo = stale if limit is None else stale[:limit]
    if not todo and not gone and index["complete"]:
        return 0
    # Embedding takes seconds to minutes; a question must not wait for it behind the lock.
    texts = [text for item_id in todo for text in current[item_id]]
    fresh = embedder.embed(texts) if texts else None
    with _lock:
        index = _load()  # only this function writes the index, so nothing moved meanwhile
        drop = set(gone) | set(todo)
        keep = ~np.isin(index["owners"], list(drop)) if len(index["owners"]) else np.zeros(0, dtype=bool)
        owners, vectors = index["owners"][keep], index["vectors"][keep] if len(index["owners"]) else index["vectors"]
        new_owners = np.asarray([item_id for item_id in todo for _ in current[item_id]], dtype=np.int64)
        new_vectors = fresh if fresh is not None else np.zeros((0, vectors.shape[1] if vectors.size else 0),
                                                               dtype=np.float32)
        items = {k: v for k, v in index["items"].items() if k not in drop}
        for item_id in todo:
            items[item_id] = {"hash": _hash(current[item_id]), "texts": current[item_id]}
        if vectors.size and new_vectors.size:
            vectors = np.vstack([vectors, new_vectors])
        elif new_vectors.size:
            vectors = new_vectors
        updated = {"items": items, "owners": np.concatenate([owners, new_owners]), "vectors": vectors,
                   "complete": len(todo) == len(stale), "model": model if model is not None else index.get("model")}
        _save(updated)
        _cache = updated
        if todo or gone:
            log.info("vector index: %d entries embedded, %d left, %d gone", len(todo), len(stale) - len(todo),
                     len(gone))
        return len(todo)


def ready() -> bool:
    with _lock:
        index = _load()
        return index["complete"] and len(index["owners"]) > 0


def search(text: str, limit: int = 50, embedder=None) -> list[tuple[int, float, str]]:
    """Entries by their best passage: (item id, score, passage), best first."""
    if embedder is None:
        return []
    with _lock:
        index = _load()
        if not len(index["owners"]):
            return []
        owners, vectors, items = index["owners"], index["vectors"], index["items"]
    query = embedder.embed([embeddings.QUERY_PREFIX + text])[0]
    scores = vectors @ query
    best: dict[int, tuple[float, int]] = {}
    position: dict[int, int] = {}
    for row, (owner, score) in enumerate(zip(owners.tolist(), scores.tolist())):
        nth = position.get(owner, 0)
        position[owner] = nth + 1
        if owner not in best or score > best[owner][0]:
            best[owner] = (score, nth)
    ranked = sorted(best.items(), key=lambda pair: pair[1][0], reverse=True)[:limit]
    return [(item_id, score, items[item_id]["texts"][nth]) for item_id, (score, nth) in ranked]
