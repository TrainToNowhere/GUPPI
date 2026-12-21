#!/usr/bin/env python3
"""The pulse of the inhabited world — counts only, from the user's real data, read only.

Infrastructure, built after a day of typing the same throwaway queries again and again (E59): what Bob builds so he
does not have to fly every probe by hand. It answers, since a date: what came in, what the parse call decided, how
dictation went, whether the rules of E55/E56 fire, where the model time goes, what complains in the log.

    python3 curious-agent/tools/pulse.py [SINCE]          # SINCE = YYYY-MM-DD, default: 7 days ago

Privacy is the design, not a flag: the database is opened read only (`mode=ro`), every query returns numbers,
every log line is reduced to a fixed pattern before it is counted — no title, no sentence, no address is printed.
Standard library only, so it runs without the project's virtualenv.
"""
import os
import re
import sqlite3
import statistics
import sys
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

# The app's closable types (stats_period.CLOSABLE, user decision 2026-11-19); plan roots are no entries to close.
OPEN_CLOSABLE = ("select count(*) from items where done = 0 and archived_at is null and plan_kind is null "
                 "and type in ('TASK', 'GOAL', 'SHOPPING_ITEM', 'IDEA')")
APPOINTMENTS_AHEAD = ("select count(*) from items where type = 'APPOINTMENT' and done = 0 and archived_at is null "
                      "and due_at >= datetime('now', 'localtime')")
DATA = Path(os.environ.get("GUPPI_DATA_DIR") or Path.home() / ".local/share/GUPPI")

# Log lines worth counting, each reduced to its kind and its numbers. Anything else is counted by logger and level.
PATTERNS = {
    "parse decided": re.compile(r"parse decided items=(\d+) changes_existing=(\w+) asks_question=(\w+)"),
    "router decided": re.compile(r"router decided new_items=(\w+) commands=(\w+) question=(\w+)"),
    "transcribed": re.compile(r"transcribed ([\d.]+) s of audio in ([\d.]+) s: (\d+) words"),
    "recording failed": re.compile(r"browser recording failed \((\w+)\)"),
    "no speech": re.compile(r"browser recording had no speech"),
    "state report": re.compile(r"state report ticked off"),
    "number repair": re.compile(r"number repair (succeeded|failed)"),
}
LINE = re.compile(r"^(\d{4}-\d\d-\d\d) [\d:]+ (\w+)\s+([\w.]+): (.*)$")


def database(since: str) -> list[str]:
    db = sqlite3.connect(f"file:{DATA / 'guppi.db'}?mode=ro", uri=True)
    one = lambda sql, *args: db.execute(sql, args).fetchone()[0]  # noqa: E731
    out = []
    modes = db.execute("select mode, count(*) from captures where created_at >= ? group by mode", (since,)).fetchall()
    out.append("captures: " + (", ".join(f"{m} {n}" for m, n in modes) or "none"))
    words = [len((r[0] or "").split()) for r in db.execute(
        "select raw_text from captures where mode = 'CAPTURE' and created_at >= ?", (since,))]
    if words:
        out.append(f"  capture length in words: median {statistics.median(words):.0f}, 30+ words {sum(w >= 30 for w in words)}")
    out.append(f"  failed: {one('select count(*) from captures where status = ? and created_at >= ?', 'FAILED', since)}")
    # Mirrors of other systems are not what the user made — the app's statistics leave them out too
    # (stats_period: external → not "created"). The first pulse counted 135 Jira tickets a filter let in for 16
    # minutes as created (E59).
    mirrors = db.execute("select external_source, count(*) from items where external_source is not null "
                         "and created_at >= ? group by external_source", (since,)).fetchall()
    out.append(f"entries created {one('select count(*) from items where external_source is null and created_at >= ?', since)}"
               f" own (+ mirrored: {', '.join(f'{src} {n}' for src, n in mirrors) or 'none'}), "
               f"done {one('select count(*) from items where done_at >= ?', since)}, "
               f"archived {one('select count(*) from items where archived_at >= ?', since)}, "
               # "Open" as the app counts it (stats_period): closable types only — a past appointment is no
               # open entry. The first pulses said 719, 142 of them appointments in the past (2026-11-27).
               f"open now {one(OPEN_CLOSABLE)} closable + "
               f"{one(APPOINTMENTS_AHEAD)} appointments ahead")
    rows = db.execute(
        "select feature, model, count(*), avg(duration_ms) from inference_log where created_at >= ? "
        "group by feature, model order by sum(duration_ms) desc limit 8", (since,)).fetchall()
    out.append("model time:")
    out += [f"  {feature:<28} {model[:34]:<34} n={n:<4} avg {avg / 1000:.1f}s" for feature, model, n, avg in rows]
    # My category: the user puts wishes there. Two waited unseen for an afternoon (E107) because the pulse did not
    # name them. Ids only — read them with guppi_category("Lot").
    # My own cues (tag "wenn-…") are left out: sixteen of them drowned the one line this is for.
    lot = [row[0] for row in db.execute(
        "select id from items where category = 'Lot' and done = 0 and archived_at is null and created_at >= ? "
        "and coalesce(tags, '') not like '%\"wenn-%' and plan_kind is null and type != 'GOAL' "
        "order by id", (since,)).fetchall()]
    out.append(f"new open in Lot: {len(lot)}" + (f" — #{', #'.join(map(str, lot))} → guppi_category('Lot')" if lot else ""))
    return out


def log(since: str) -> list[str]:
    counts, numbers, other = Counter(), {k: [] for k in PATTERNS}, Counter()
    path = DATA / "guppi.log"
    if not path.exists():
        return ["log: none"]
    with path.open(encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            match = LINE.match(raw.rstrip("\n"))
            if not match or match.group(1) < since:
                continue
            _, level, logger, message = match.groups()
            for kind, pattern in PATTERNS.items():
                found = pattern.search(message)
                if found:
                    counts[kind] += 1
                    numbers[kind].append(found.groups())
                    break
            else:
                if level in ("WARNING", "ERROR", "CRITICAL"):
                    other[f"{level} {logger}"] += 1
    out = ["log:"]
    decided = numbers["parse decided"]
    if decided:
        out.append(f"  parse decided {len(decided)}: with entries {sum(int(i) > 0 for i, _, _ in decided)}, "
                   f"change {sum(c == 'True' for _, c, _ in decided)}, question {sum(q == 'True' for _, _, q in decided)}")
    if numbers["router decided"]:
        out.append(f"  router decided {len(numbers['router decided'])} (only with attached entries since E55)")
    talks = numbers["transcribed"]
    if talks:
        factors = [float(took) / max(float(audio), 0.1) for audio, took, _ in talks]
        out.append(f"  transcribed {len(talks)}: audio median {statistics.median(float(a) for a, _, _ in talks):.0f}s, "
                   f"real-time factor median {statistics.median(factors):.2f}")
    for kind in ("recording failed", "no speech", "state report", "number repair"):
        if counts[kind]:
            detail = Counter(g[0] for g in numbers[kind] if g) if kind in ("recording failed", "number repair") else ""
            out.append(f"  {kind}: {counts[kind]} {dict(detail) if detail else ''}".rstrip())
    out += [f"  {name}: {n}" for name, n in other.most_common(6)]
    return out


def crashes(since: str) -> list[str]:
    """Native crashes (faulthandler, E123) and colibri's lost graphics card (E146/E147) — files nobody opens.

    The chime race of 01.12. sat in crash.log for hours before I looked (E145); a card lost and restarted leaves only
    a line in colibri's log. Counts, times and GUPPI's own frames only — code paths, no data of the user."""
    out = []
    crash = DATA / "crash.log"
    if crash.exists() and crash.stat().st_size:
        changed = date.fromtimestamp(crash.stat().st_mtime).isoformat()
        text = crash.read_text(encoding="utf-8", errors="replace")
        frames = Counter(re.findall(r'File "[^"]*/(guppi/[\w/]+\.py)", line \d+', text))
        where = ", ".join(name for name, _ in frames.most_common(2)) or "no GUPPI frame"
        mark = "NEW " if changed >= since else ""
        out.append(f"crash.log: {mark}{text.count('Fatal Python error')} trace(s), last written {changed} ({where})")
    colibri = Path(__file__).resolve().parents[2] / "colibri_web.log"
    if colibri.exists():
        text = colibri.read_text(encoding="utf-8", errors="replace")
        lost, restarted = text.count("the device was lost"), text.count("colibri restarted to get it back")
        if lost or restarted or "giving up" in text:
            gave_up = ", GAVE UP (on the CPU)" if "giving up" in text else ""
            out.append(f"colibri since its start: card lost {lost}, restarted by the supervisor {restarted}{gave_up}")
    return out


def main() -> None:
    since = sys.argv[1] if len(sys.argv) > 1 else (date.today() - timedelta(days=7)).isoformat()
    print(f"pulse since {since} ({DATA})")
    for line in database(since) + log(since) + crashes(since):
        print(line)


if __name__ == "__main__":
    main()
