"""E135: how should words and meaning be weighed in Ask's search?

The app's own retrieval (services/retrieval.py, services/vector_index.py) on an ask_recall scratch dir — its DB
copy, its questions, and a vector index built there (vector_index.refresh with GUPPI_DATA_DIR set to the dir).
Recorded per question once: the vector ranking and the BM25 ranking; then the reciprocal rank fusion is swept over
the BM25 weight and the constant k, counting how often the asked-about entry lands in the top 20.

Tune on one scratch dir, then check the winner on another (`--check`), so the numbers are not fitted to one sample.
Only counts are printed.

Usage: .venv/bin/python curious-agent/tools/fusion_sweep.py <scratch dir> [--check <other scratch dir>]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

WEIGHTS = (0.0, 0.25, 0.5, 0.75, 1.0, 1.5, 2.0)
KS = (5, 15, 30, 60, 100)
TOP = 20


def rankings(scratch: Path) -> list[tuple[int, list[int], list[int]]]:
    """(target id, vector ranking, BM25 ranking) per question — computed in a child process with the dir as data."""
    code = (
        "import json, sys\n"
        "from guppi.db.engine import init_db\n"
        "init_db()\n"
        "from guppi.services import embeddings, retrieval, vector_index\n"
        "import os, re\n"
        "if os.environ.get('BM25_TERMS') == 'snowball':\n"
        "    import snowballstemmer\n"
        "    stem = snowballstemmer.stemmer('german').stemWord\n"
        "    def terms(text):\n"
        "        words = re.findall(r'[a-zäöüß0-9]+', (text or '').casefold())\n"
        "        return [stem(w) for w in words if w not in retrieval._STOP and len(w) > 2]\n"
        "    retrieval._terms = terms\n"
        "asked = json.load(open(sys.argv[1]))\n"
        "engine = embeddings.get()\n"
        "items = vector_index._unarchived()\n"
        "out = []\n"
        "for q in asked:\n"
        "    for kind in ('natural', 'paraphrased'):\n"
        "        if not q[kind]: continue\n"
        "        by_meaning = [i for i, _, _ in vector_index.search(q[kind], limit=retrieval.CANDIDATES, embedder=engine)]\n"
        "        out.append([q['id'], by_meaning, retrieval.bm25_ranking(q[kind], items)[:retrieval.CANDIDATES]])\n"
        "print(json.dumps(out))\n"
    )
    env = {**os.environ, "GUPPI_DATA_DIR": str(scratch)}
    result = subprocess.run([sys.executable, "-c", code, str(scratch / "questions.json")], env=env, cwd=ROOT,
                            capture_output=True, text=True, check=True)
    return json.loads(result.stdout.strip().splitlines()[-1])


def fused(by_meaning: list[int], by_words: list[int], weight: float, k: int) -> list[int]:
    score: dict[int, float] = {}
    for rank, item_id in enumerate(by_meaning):
        score[item_id] = score.get(item_id, 0.0) + 1.0 / (k + rank + 1)
    for rank, item_id in enumerate(by_words):
        score[item_id] = score.get(item_id, 0.0) + weight / (k + rank + 1)
    return sorted(score, key=score.get, reverse=True)


def hits(data, weight: float, k: int) -> int:
    return sum(target in fused(meaning, words, weight, k)[:TOP] for target, meaning, words in data)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--check")
    parser.add_argument("--terms", choices=("prefix", "snowball"), default="prefix",
                        help="BM25 stems: the first six letters (as built) or the German Snowball stemmer (E136)")
    args = parser.parse_args()
    os.environ["BM25_TERMS"] = args.terms
    tune = rankings(Path(args.scratch).resolve())
    table = {(w, k): hits(tune, w, k) for w in WEIGHTS for k in KS}
    print(f"tune set: {len(tune)} questions, top {TOP}; BM25 weight × k")
    print("weight " + " ".join(f"k={k:<4}" for k in KS))
    for w in WEIGHTS:
        print(f"{w:<6} " + " ".join(f"{table[(w, k)]:<6}" for k in KS))
    best = max(table, key=lambda key: (table[key], key == (1.0, 60)))
    print(f"best {best} → {table[best]}; today's (1.0, 60) → {table[(1.0, 60)]}")
    if args.check:
        check = rankings(Path(args.check).resolve())
        print(f"check set: {len(check)} questions — best {hits(check, *best)}, today's {hits(check, 1.0, 60)}")


if __name__ == "__main__":
    main()
