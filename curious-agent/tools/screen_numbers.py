"""E87: is the number repair worth its round on screen-sized captures?

The user captured screen snapshots (OCR, 1100–1700 characters, one entry each). On them the number repair
(a second model call, `parse_items_repair_numbers`) ran three times: two failed, one succeeded, ~53 s each.
This re-runs the parse of the user's long captures of one day on a COPY of the database with the user's model
and records, per capture: figures in the input, figures missing after the first answer, figures still missing
after the repair, and the seconds of both calls. Counts only — no text is printed.

Usage: .venv/bin/python curious-agent/tools/screen_numbers.py <scratch-dir> [--day 2026-11-26] [--min-chars 800]
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

REAL_DB = Path.home() / ".local/share/GUPPI/guppi.db"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("scratch")
    parser.add_argument("--day", default=time.strftime("%Y-%m-%d"))
    parser.add_argument("--min-chars", type=int, default=800)
    args = parser.parse_args()
    scratch = Path(args.scratch).resolve()
    if str(scratch).startswith(str(REAL_DB.parent)):
        sys.exit("the scratch dir must not be the real data dir")
    scratch.mkdir(parents=True, exist_ok=True)
    copy = scratch / "guppi.db"
    if not copy.exists():
        subprocess.run(["sqlite3", "-readonly", str(REAL_DB), f".backup '{copy}'"], check=True)
    os.environ["GUPPI_DATA_DIR"] = str(scratch)

    from datetime import datetime

    from sqlalchemy import func, select

    from guppi.db.engine import init_db, session

    init_db()
    from guppi import pipeline as pipeline_module
    from guppi.db.models import Capture, CaptureMode
    from guppi.llm.client import default_client

    with session() as s:
        rows = list(s.execute(
            select(Capture.id, Capture.raw_text, Capture.created_at).where(
                Capture.mode == CaptureMode.CAPTURE,
                func.date(Capture.created_at) == args.day,
                func.length(Capture.raw_text) >= args.min_chars,
            ).order_by(Capture.id)
        ).all())

    # Watch the two calls and the missing figures without changing what the pipeline does.
    client = default_client()
    calls: list[tuple[str, float]] = []
    original = client.structured

    def timed(feature, *a, **kw):
        started = time.monotonic()
        try:
            return original(feature, *a, **kw)
        finally:
            calls.append((feature, time.monotonic() - started))

    client.structured = timed
    counted: list[list[str]] = []
    lost = pipeline_module.lost_numbers

    def spy(text, fields):
        result = lost(text, fields)
        counted.append(list(result))
        return result

    pipeline_module.lost_numbers = spy
    pipe = pipeline_module.Pipeline(client)
    out = []
    for capture_id, text, created in rows:
        calls.clear()
        counted.clear()
        error = None
        try:
            pipe._parse_items(text, created or datetime.now())
        except Exception as failure:  # noqa: BLE001 — a measurement records failures
            error = type(failure).__name__
        figures = len(lost(text, ""))  # every figure of the input, by the pipeline's own rule
        out.append({
            "id": capture_id, "chars": len(text), "figures": figures,
            "missing_first": len(counted[0]) if counted else 0,
            "missing_after": len(counted[1]) if len(counted) > 1 else None,
            "parse_s": round(sum(t for f, t in calls if f == "parse_items"), 1),
            "repair_s": round(sum(t for f, t in calls if f == "parse_items_repair_numbers"), 1),
            "error": error,
        })
        (scratch / "screen_numbers.json").write_text(json.dumps(out, indent=1))
        print(json.dumps(out[-1]), flush=True)

    repaired = [r for r in out if r["missing_after"] is not None]
    print(f"captures {len(out)} · with a repair round {len(repaired)}"
          f" · figures missing first {sum(r['missing_first'] for r in out)}"
          f" · still missing after repair {sum(r['missing_after'] for r in repaired)}"
          f" · repair s median {statistics.median([r['repair_s'] for r in repaired]) if repaired else '-'}"
          f" · parse s median {statistics.median([r['parse_s'] for r in out]) if out else '-'}")


if __name__ == "__main__":
    main()
