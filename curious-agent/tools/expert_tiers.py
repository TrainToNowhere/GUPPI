"""E143: what do colibri's expert tiers buy on this machine — speed per GPU budget, speed per RAM cap?

The loaded model (qwen3-coder-30b-a3b, 6144 routed experts of 2.5 MiB) keeps its dense part on a 4 GB laptop GPU, a
small tier of the hottest experts beside it, and every expert in a host pool in RAM (14.7 GiB). Two knobs move the
split: `COLI_VK_TIER_RESERVE_GB` (GPU memory left free; less reserve, more experts on the card) and
`COLI_VK_TIER_HOST_GB` (the host pool; less pool, more RAM free, cold experts read from disk).

This tool measures ONE configuration — whatever colibri runs right now. Restarting colibri with another setting is
done outside, by hand; the label names the setting. It replays the same typed captures through the real parse call
(`Pipeline._parse_items`, on a DB copy, at each capture's own time), one warm-up first, and records per call the two
phases colibri streams: prompt tokens per second and generated tokens per second. Then colibri's resident memory.
Counts only; no text of a capture is printed or stored.

Usage: .venv/bin/python curious-agent/tools/expert_tiers.py <scratch dir> <label> [--n 10]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REAL_DIR = Path.home() / ".local/share/GUPPI"


def colibri_rss_gib() -> float | None:
    """The resident memory of colibri's engine process (`qwen36`), in GiB."""
    found = subprocess.run(["pgrep", "-x", "qwen36"], capture_output=True, text=True).stdout.split()
    if not found:
        return None
    for line in Path(f"/proc/{found[0]}/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024 / 1024
    return None


def mem_available_gib() -> float:
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) / 1024 / 1024
    return 0.0


def pick(db: Path, n: int) -> list[dict]:
    """The n most recent typed captures of 5 words or more — fixed once, stored in the scratch dir."""
    import sqlite3

    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "select id, raw_text, created_at from captures where mode = 'CAPTURE' and status = 'DONE' "
        "order by id desc"
    ).fetchall()
    return [{"id": i, "text": t, "at": a} for i, t, a in rows if t and len(t.split()) >= 5][:n]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("label")
    parser.add_argument("--n", type=int, default=10)
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DIR)):
        sys.exit("the scratch dir must not be the real data dir")
    scratch.mkdir(parents=True, exist_ok=True)
    os.environ["GUPPI_DATA_DIR"] = str(scratch)  # before guppi is imported: the copy is the data
    sys.path.insert(0, str(ROOT))
    if not (scratch / "guppi.db").exists():
        subprocess.run(["sqlite3", "-readonly", str(REAL_DIR / "guppi.db"), f".backup '{scratch / 'guppi.db'}'"],
                       check=True)
    from guppi.db.engine import init_db

    init_db()
    from guppi.llm import colibri
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline

    chosen = scratch / "captures.json"
    if not chosen.exists():
        chosen.write_text(json.dumps([c["id"] for c in pick(scratch / "guppi.db", args.n)]))
    ids = json.loads(chosen.read_text())
    captures = {c["id"]: c for c in pick(scratch / "guppi.db", 10_000)}

    calls: list[dict] = []
    real_read = colibri.ColibriClient._read_stream

    def measured(self, payload, on_token):
        text, stats = real_read(self, payload, on_token)
        calls.append(dict(stats))
        return text, stats

    colibri.ColibriClient._read_stream = measured
    pipeline = Pipeline(default_client())
    first = captures[ids[0]]
    pipeline._parse_items(first["text"], datetime.fromisoformat(first["at"]))  # warm-up, not counted
    calls.clear()
    started = time.monotonic()
    failed = 0
    for capture_id in ids:
        capture = captures[capture_id]
        try:
            pipeline._parse_items(capture["text"], datetime.fromisoformat(capture["at"]))
        except Exception:  # noqa: BLE001 — a measurement records failures
            failed += 1
    wall = time.monotonic() - started

    def rate(tokens: str, ms: str) -> list[float]:
        return [c[tokens] / (c[ms] / 1000) for c in calls if c.get(tokens) and c.get(ms)]

    pp, tg = rate("prompt_tokens", "prompt_ms"), rate("output_tokens", "generation_ms")
    result = {
        "label": args.label, "at": datetime.now().isoformat(timespec="seconds"), "captures": len(ids),
        "calls": len(calls), "failed": failed, "wall_s": round(wall, 1),
        "pp_tok_s": round(statistics.median(pp), 1) if pp else None,
        "tg_tok_s": round(statistics.median(tg), 2) if tg else None,
        "output_tokens": sum(c.get("output_tokens") or 0 for c in calls),
        "colibri_rss_gib": round(colibri_rss_gib() or 0, 2), "mem_available_gib": round(mem_available_gib(), 2),
    }
    path = scratch / "results.json"
    results = json.loads(path.read_text()) if path.exists() else []
    path.write_text(json.dumps([*results, result], indent=1))
    print(json.dumps(result))


if __name__ == "__main__":
    main()
