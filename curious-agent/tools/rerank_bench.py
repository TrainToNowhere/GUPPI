"""E137: does a reranker put the asked-about entry higher than Ask's rank fusion does?

On an ask_recall scratch dir with a built vector index (as for fusion_sweep.py): for every question the app's own
fusion (services/retrieval.py) gives the top CANDIDATES; the Qwen3 reranker (onnx_rerank.py) scores each candidate
(its best passage, else its head and the start of its notes) and the list is sorted again. Recorded: is the entry in
the top 5 / 10 / 20 before and after, and the seconds the reranking costs per question. Counts only; per-question
results stay in the scratch dir (rerank.json), so a stopped run continues.

Usage: .venv/bin/python curious-agent/tools/rerank_bench.py <scratch dir> [--candidates 30]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = Path(__file__).resolve().parent
KS = (5, 10, 20)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--candidates", type=int, default=30)
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    os.environ["GUPPI_DATA_DIR"] = str(scratch)  # before guppi is imported: the copy is the data
    sys.path[:0] = [str(ROOT), str(TOOLS)]
    from guppi.db.engine import init_db

    init_db()
    from onnx_rerank import OnnxReranker

    from guppi.services import chunking, items as items_service, retrieval

    asked = json.loads((scratch / "questions.json").read_text())
    path = scratch / "rerank.json"
    done = json.loads(path.read_text()) if path.exists() else []
    seen = {(r["id"], r["kind"]) for r in done}
    reranker = OnnxReranker()
    for question in asked:
        for kind in ("natural", "paraphrased"):
            if not question[kind] or (question["id"], kind) in seen:
                continue
            hits = retrieval.search(question[kind], limit=args.candidates)
            documents = []
            for hit in hits:
                if hit.passage:
                    documents.append(hit.passage)
                else:
                    item = items_service.get(hit.item_id)
                    documents.append(f"{chunking.head(item)}\n{' '.join((item.notes or '').split())[:1200]}")
            started = time.monotonic()
            scores = reranker.score(question[kind], documents)
            seconds = time.monotonic() - started
            fused = [hit.item_id for hit in hits]
            reranked = [item_id for _, item_id in sorted(zip(scores, fused), key=lambda pair: -pair[0])]
            done.append({"id": question["id"], "kind": kind, "seconds": round(seconds, 1),
                         "fused": {k: question["id"] in fused[:k] for k in KS},
                         "reranked": {k: question["id"] in reranked[:k] for k in KS}})
            path.write_text(json.dumps(done))
    print(f"questions {len(done)}, candidates {args.candidates}, "
          f"rerank seconds median {sorted(r['seconds'] for r in done)[len(done) // 2]}")
    for name in ("fused", "reranked"):
        print(f"{name:9} " + " · ".join(f"top{k} {sum(r[name][str(k)] if str(k) in r[name] else r[name][k] for r in done)}"
                                         f"/{len(done)}" for k in KS))


if __name__ == "__main__":
    main()
