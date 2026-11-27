#!/usr/bin/env python3
"""E72: one bench for the capture prompt (parse_items.txt) — is a shorter or changed prompt as good, and faster?

The user (2026-11-25): "optimiere das so lange, bis es keine messbare veränderung mehr gibt". Every corpus that guards
the parse prompt, in one run, with one model and one prompt file, on a throwaway database:

    flags  — E53/E55's 80 labelled sentences: new / command / question (route_rule.py); scored like no_router.py
    fact   — E45: a statement about a product is a NOTE, a purchase a SHOPPING_ITEM (fact_or_purchase.py, 32)
    dates  — new with E72, written before the prompt was touched: date, time and series as the app stores them
    moves  — E48: "Rechnung Müller erst nächste Woche" moves the entry (elliptic_move.py, 16)
    states — E56: "Präsentation ist fertig" ticks the entry off (state_reports.py)

Besides the hits: prompt and output tokens, writing time, repair rounds, and invented title words (a title word whose
stem the input does not contain — "Projektupdate Stadtwerke" for a slide that never names Stadtwerke).

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/parse_bench.py \
        [--model colibri/qwen3.6-colibri] [--prompt FILE] [--only flags,dates] [--json OUT]

Invented sentences only; nothing of the user's is read.
"""
import argparse
import json
import re
import statistics
import sys
import time
from datetime import datetime

sys.path.insert(0, "curious-agent/tools")

# Wednesday — every date below is relative to it.
NOW = datetime(2026, 11, 25, 10, 0)

# (sentence, accepted (due_date, due_time, recurrence) of the dated entry — or None: no entry has a date)
DATES_SET_1 = [
    ("Morgen um 9 Zahnarzt anrufen", [("2026-11-26", "09:00", None)]),
    ("Freitag 14 Uhr Meeting mit Jonas", [("2026-11-27", "14:00", None)]),
    ("Übermorgen Reifen wechseln", [("2026-11-27", None, None)]),
    ("Am 15.12. Weihnachtsfeier planen", [("2026-12-15", None, None)]),
    ("Nächsten Montag Präsentation abgeben", [("2026-11-30", None, None)]),
    ("Jeden Dienstag um 8 Teammeeting", [("2026-12-01", "08:00", "weekly:1")]),
    ("Jeden zweiten Donnerstag Retro um 15:30", [("2026-11-26", "15:30", "weekly:2")]),
    ("Am 1. jedes Monats Miete überweisen", [("2026-12-01", None, "monthly_date")]),
    ("Milch kaufen", None),
    ("Heute um 19 Uhr Training", [("2026-11-25", "19:00", None)]),
    ("In drei Tagen Bericht fertig machen", [("2026-11-28", None, None)]),
    ("Friseur am 3. Dezember um halb zehn", [("2026-12-03", "09:30", None)]),
    ("Täglich um 8 Tabletten nehmen", [("2026-11-26", "08:00", "daily:1"), ("2026-11-25", "08:00", "daily:1")]),
    ("Idee: einen Newsletter für Bestandskunden starten", None),
]
DATES_SET_2 = [  # held out
    ("Donnerstag 10 Uhr Arzt", [("2026-11-26", "10:00", None)]),
    ("Am Samstag Geburtstag von Oma", [("2026-11-28", None, None)]),
    ("Nächste Woche Mittwoch Kundentermin um 11", [("2026-12-02", "11:00", None)]),
    ("Jeden Montag um 9 Uhr Wochenplanung", [("2026-11-30", "09:00", "weekly:1")]),
    ("Alle zwei Wochen freitags Rasen mähen", [("2026-11-27", None, "weekly:2")]),
    ("Am 24. Dezember um 18 Uhr Bescherung", [("2026-12-24", "18:00", None)]),
    ("Morgen früh um 7:30 Flug nach Berlin", [("2026-11-26", "07:30", None)]),
    ("Rechnung Müller schreiben", None),
    ("In zwei Wochen Zahnreinigung", [("2026-12-09", None, None)]),
    ("Sonntag Brötchen holen", [("2026-11-29", None, None)]),
    ("Am 10.1. Inventur", [("2027-01-10", None, None)]),
    ("Heute um 16 Uhr Call mit Anna", [("2026-11-25", "16:00", None)]),
    ("Jeden 15. im Monat Bericht schicken", [("2026-12-15", None, "monthly_date")]),
    ("Einkaufen: Brot und Butter", None),
    ("Übermorgen um 13 Uhr Mittagessen mit Lisa", [("2026-11-27", "13:00", None)]),
]


def stems(text: str) -> set[str]:
    return {word.casefold()[:5] for word in re.findall(r"[^\W\d_]{4,}", text or "")}


def invented(title: str, source: str) -> list[str]:
    """Title words of four letters and more whose first five letters the input does not contain."""
    have = stems(source)
    return [w for w in re.findall(r"[^\W\d_]{4,}", title or "") if w.casefold()[:5] not in have]


class Bench:
    def __init__(self, model: str):
        from guppi.llm.client import default_client
        from guppi.pipeline import Pipeline
        from guppi.services import settings

        # Only colibri is shared with other programs; Ollama's queue is GUPPI's own.
        self.shared = model.startswith("colibri/")
        settings.set("model_standard", model)
        settings.set("model_router", "")
        settings.set("openrouter_enabled", "0")
        self.pipeline = Pipeline(default_client())
        self.calls: list[dict] = []
        self.inventions: list[str] = []
        self.failures: int = 0  # answers that stayed invalid after the repair round

    def wipe(self) -> None:
        from guppi.db.engine import session
        from guppi.db.models import Item

        with session() as s:
            s.query(Item).delete()

    def measured(self, run):
        """Run one case and collect the parse rows it wrote.

        colibri is shared with other programs: a case waits until it is free, and a queue timeout (HTTP 429 after
        five minutes behind someone else's 20 000-token prompt — v0c's first run died of it) is tried again.
        """
        from guppi.db.engine import session
        from guppi.db.models import InferenceLog
        from guppi.llm import colibri
        from guppi.llm.client import SchemaValidationFailed
        from guppi.llm.openrouter import OpenRouterError
        from guppi.llm.schemas import ParsedItems

        with session() as s:
            before = s.query(InferenceLog.id).order_by(InferenceLog.id.desc()).limit(1).scalar() or 0
        for attempt in range(4):
            waited = 0
            while self.shared and not colibri._idle(colibri.base_url()) and waited < 3600:
                time.sleep(5)
                waited += 5
            try:
                result = run()
                break
            except SchemaValidationFailed:
                # A failed capture in the app; here a miss of its case, not the end of the run
                # (qwen3-coder-30b's first failure stopped the whole bench, 2026-11-27).
                self.failures += 1
                result = ParsedItems(items=[], changes_existing=False, asks_question=False)
                break
            except OpenRouterError as error:
                if "HTTP 429" not in str(error) or attempt == 3:
                    raise
                print(f"        colibri queue timeout — again ({attempt + 1})", flush=True)
        with session() as s:
            rows = s.query(InferenceLog).filter(InferenceLog.id > before).all()
            for row in rows:
                if row.feature.startswith("parse_items"):
                    self.calls.append({
                        "feature": row.feature, "prompt": row.prompt_tokens or 0, "output": row.output_tokens or 0,
                        "ms": row.duration_ms, "gen_ms": row.generation_ms, "retries": row.validation_retries,
                    })
        return result

    def note_titles(self, titles: list[str], source: str) -> None:
        for title in titles:
            extra = invented(title, source)
            if extra:
                self.inventions.append(f"{title!r} ← {source!r}: {extra}")


def run_flags(bench: Bench) -> dict:
    from route_rule import CORPUS, HELD_OUT

    expected = {"new": (True, False, False), "command": (False, True, False), "question": (False, False, True)}
    out = {}
    for label, corpus in (("set 1", CORPUS), ("held out", HELD_OUT)):
        hits, total, misses = 0, 0, []
        for text, kind in corpus:
            if kind == "mixed":
                continue
            parsed = bench.measured(lambda: bench.pipeline._parse_items(text, NOW))
            got = (bool(parsed.items), parsed.changes_existing, parsed.asks_question)
            ok = got == expected[kind]
            hits, total = hits + ok, total + 1
            if not ok:
                misses.append(f"{kind}: {text} -> items {len(parsed.items)} change {got[1]} question {got[2]}")
            if kind == "new":
                bench.note_titles([item.title for item in parsed.items], text)
        out[label] = {"hits": hits, "total": total, "misses": misses}
    return out


def run_fact(bench: Bench) -> dict:
    from fact_or_purchase import SET_1, SET_2

    out = {}
    for label, corpus in (("set 1", SET_1), ("held out", SET_2)):
        hits, total, misses = 0, 0, []
        for want, sentences in corpus.items():
            for text in sentences:
                parsed = bench.measured(lambda: bench.pipeline._parse_items(text, NOW))
                ok = any(item.type == "SHOPPING_ITEM" for item in parsed.items) == (want == "buy")
                hits, total = hits + ok, total + 1
                if not ok:
                    misses.append(f"{want}: {text} -> {[(i.type, i.title) for i in parsed.items]}")
                bench.note_titles([item.title for item in parsed.items], text)
        out[label] = {"hits": hits, "total": total, "misses": misses}
    return out


def run_dates(bench: Bench) -> dict:
    from guppi.services import items as items_service

    out = {}
    for label, corpus in (("set 1", DATES_SET_1), ("held out", DATES_SET_2)):
        hits, misses = 0, []
        for text, accepted in corpus:
            bench.wipe()
            summary = bench.measured(lambda: bench.pipeline.process(text, now=NOW))
            created = [items_service.get(entry["id"]) for entry in summary.get("created", [])]
            created = [item for item in created if item is not None]
            got = [
                (item.due_at.strftime("%Y-%m-%d") if item.due_at else None,
                 item.due_at.strftime("%H:%M") if item.due_at and item.due_at.strftime("%H:%M") != "00:00" else None,
                 item.recurrence)
                for item in created
            ]
            if accepted is None:
                ok = bool(created) and all(g == (None, None, None) for g in got)
            else:
                ok = any(g in accepted for g in got)
            hits += ok
            if not ok:
                misses.append(f"{text} -> {got}")
            bench.note_titles([item.title for item in created], text)
        out[label] = {"hits": hits, "total": len(corpus), "misses": misses}
    bench.wipe()
    return out


def run_moves(bench: Bench) -> dict:
    from datetime import timedelta

    from elliptic_move import SET_1, SET_2
    from guppi.db.models import ItemType
    from guppi.services import items as items_service

    out = {}
    for label, corpus in (("set 1", SET_1), ("held out", SET_2)):
        hits, misses = 0, []
        for want, seed_title, text in corpus:
            bench.wipe()
            seed_due = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
            seed = items_service.create(type=ItemType.TASK, title=seed_title, due_at=seed_due)
            summary = bench.measured(lambda: bench.pipeline.process(text))
            after = items_service.get(seed.id)
            created = [c for c in summary.get("created", []) if items_service.get(c["id"]) is not None]
            moved = after is not None and after.due_at != seed_due
            got = "move" if moved and not created else "new" if created and not moved else "mixed"
            hits += got == want
            if got != want:
                misses.append(f"{want}: {text} -> {got}")
        out[label] = {"hits": hits, "total": len(corpus), "misses": misses}
    bench.wipe()
    return out


def run_states(bench: Bench) -> dict:
    from state_reports import CASES, HELD_OUT, run_case

    out = {}
    for label, corpus in (("set 1", CASES), ("held out", HELD_OUT)):
        hits, misses = 0, []
        for text, seeds, expected in corpus:
            bench.wipe()
            ok, what = bench.measured(lambda: run_case(text, seeds, expected))
            hits += ok
            if not ok:
                misses.append(f"{text} -> {what}")
        out[label] = {"hits": hits, "total": len(corpus), "misses": misses}
    bench.wipe()
    return out


CORPORA = {"flags": run_flags, "fact": run_fact, "dates": run_dates, "moves": run_moves, "states": run_states}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default="colibri/qwen3.6-colibri")
    parser.add_argument("--prompt", help="a parse_items.txt to measure instead of the app's")
    parser.add_argument("--only", default=",".join(CORPORA))
    parser.add_argument("--json", help="write the result here")
    args = parser.parse_args()

    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm import prompts

    if args.prompt:
        text = open(args.prompt, encoding="utf-8").read()
        original = prompts.load
        prompts.load = lambda name, with_language_rule=True: (
            text + (prompts.language_rule() if with_language_rule else "")
            if name == "parse_items" else original(name, with_language_rule)
        )

    bench = Bench(args.model)
    started = time.monotonic()
    result = {"model": args.model, "prompt": args.prompt or "app", "corpora": {}}
    for name in args.only.split(","):
        result["corpora"][name] = CORPORA[name](bench)
        for label, part in result["corpora"][name].items():
            print(f"{name:<7} {label:<9} {part['hits']:>3}/{part['total']:<3}", flush=True)
            for miss in part["misses"]:
                print(f"        MISS {miss}", flush=True)

    first = [c for c in bench.calls if c["feature"] == "parse_items"]
    repairs = [c for c in bench.calls if c["feature"] != "parse_items"]
    gen = [c["gen_ms"] for c in first if c["gen_ms"]]
    result["summary"] = {
        "hits": sum(p["hits"] for c in result["corpora"].values() for p in c.values()),
        "total": sum(p["total"] for c in result["corpora"].values() for p in c.values()),
        "parse_calls": len(first),
        "repair_calls": len(repairs),
        "retries": sum(c["retries"] for c in bench.calls),
        "prompt_tokens_mean": round(statistics.mean(c["prompt"] for c in first)) if first else None,
        "output_tokens_mean": round(statistics.mean(c["output"] for c in first)) if first else None,
        "writing_s_median": round(statistics.median(gen) / 1000, 1) if gen else None,
        "duration_s_median": round(statistics.median(c["ms"] for c in first) / 1000, 1) if first else None,
        "invented_titles": len(bench.inventions),
        "failed_answers": bench.failures,
        "minutes": round((time.monotonic() - started) / 60, 1),
    }
    result["inventions"] = bench.inventions
    print(json.dumps(result["summary"], ensure_ascii=False))
    for line in bench.inventions:
        print("  INVENTED", line)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(result, handle, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
