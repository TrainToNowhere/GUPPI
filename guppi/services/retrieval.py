"""Ask's search by words and by meaning (journal E132–E133).

BM25 over title, notes, category and tags of the unarchived entries (read from
the database, so never behind) and the vector index (services/vector_index.py),
joined by reciprocal rank fusion. On the user's data (E132, 120 questions, top 20)
words alone found 70, meaning alone 75, both together 84 — each covers the other's
misses: words find what the question names, meaning what it paraphrases.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from guppi.services import embeddings, vector_index

LIMIT = 20
FUSION_K = 60
CANDIDATES = 200
# A hit the chat names (E165): within this of the best meaning score, or the best by words. On E155b and E139 the
# shown entries still held every target the first five held (22 of 43, 12 of 21), but a median of 1 and 3, not 5.
CLOSE_DELTA = 0.05

_STOP = set(
    "der die das den dem des ein eine einen einem einer und oder aber ich mir mich mein meine meinen meiner wir "
    "was wie wo wer wann warum welche welcher welches welchen ist sind war habe hab hat haben gibt gab es zu zum "
    "zur von vom mit für fuer auf an am im in aus bei über ueber noch schon nicht kein keine nur auch denn mal "
    "dass da hier dort wieder bitte etwas alles alle sich sie er man so um bis nach vor als wenn ob".split()
)


@dataclass(frozen=True)
class Hit:
    item_id: int
    passage: str | None  # the best passage from the vector index, None when only the words found it
    close: bool = True  # near the best hit: the chat names it (E165); the answer model reads every hit


def _terms(text: str) -> list[str]:
    words = re.findall(r"[a-zäöüß0-9]+", (text or "").casefold())
    return [word[:6] for word in words if word not in _STOP and len(word) > 2]  # a crude German stem (E83)


def bm25_ranking(text: str, items) -> list[int]:
    docs = {item.id: Counter(_terms(" ".join([item.title or "", item.notes or "", item.category or "",
                                              " ".join(item.tags or [])]))) for item in items}
    if not docs:
        return []
    lengths = {i: sum(c.values()) for i, c in docs.items()}
    average = (sum(lengths.values()) / len(lengths)) or 1.0
    frequency = Counter(term for counts in docs.values() for term in counts)
    total, query = len(docs), _terms(text)

    def score(doc: int) -> float:
        counts, value = docs[doc], 0.0
        for term in query:
            if term in counts:
                idf = math.log(1 + (total - frequency[term] + 0.5) / (frequency[term] + 0.5))
                tf = counts[term]
                value += idf * tf * 2.2 / (tf + 1.2 * (0.25 + 0.75 * lengths[doc] / average))
        return value

    scored = {doc: score(doc) for doc in docs}
    return [doc for doc in sorted(scored, key=scored.get, reverse=True) if scored[doc] > 0]


def fuse(*rankings: list[int], k: int = FUSION_K) -> list[int]:
    total: dict[int, float] = {}
    for ranking in rankings:
        for rank, item_id in enumerate(ranking[:CANDIDATES]):
            total[item_id] = total.get(item_id, 0.0) + 1.0 / (k + rank + 1)
    return sorted(total, key=total.get, reverse=True)


def close_hits(scores: dict[int, float], by_words: list[int]) -> set[int]:
    """The hits worth naming: near the best by meaning, and the best by words."""
    top = max(scores.values(), default=0.0)
    return {item_id for item_id, score in scores.items() if score >= top - CLOSE_DELTA} | set(by_words[:1])


def search(text: str, limit: int = LIMIT, embedder="default") -> list[Hit]:
    """The entries a question is most likely about, best first — empty without the vector index."""
    engine = embeddings.get() if embedder == "default" else embedder
    if engine is None:
        return []
    by_meaning = vector_index.search(text, limit=CANDIDATES, embedder=engine)
    if not by_meaning:
        return []
    passages = {item_id: passage for item_id, _, passage in by_meaning}
    by_words = bm25_ranking(text, vector_index._unarchived())
    close = close_hits({item_id: score for item_id, score, _ in by_meaning}, by_words)
    return [Hit(item_id, passages.get(item_id), item_id in close)
            for item_id in fuse([item_id for item_id, _, _ in by_meaning], by_words)[:limit]]
