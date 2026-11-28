"""Model benchmark for the parse pipeline (DESKTOP_PLAN.md §4 / M2).

Runs realistic German test inputs through router + parse calls (NO database
writes) against several local models (colibri) and writes a Markdown report.

Two modes:
  full  (default) — 14 inputs, report for MANUAL assessment. Minutes per model,
                    but it is the only mode that shows German quality.
  quick (--quick) — 21 inputs with automatically checked expectations (incl.
                    category choice from the fixed list). Answers
                    "is this model usable at all" in ~2 min per model. It does
                    NOT judge wording, so it does not replace a full run.

Usage:
    python scripts/benchmark_parse.py [model ...]
    python scripts/benchmark_parse.py --quick qwen3:4b gemma3:4b
"""

from __future__ import annotations

import argparse
import tempfile
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from guppi.db.engine import init_db
from guppi.llm import prompts
from guppi.llm import colibri
from guppi.llm.client import LlmClient, SchemaValidationFailed
from guppi.llm.schemas import ParsedCommands, RouterResult, parsed_items_schema
from guppi.services import settings

# colibri serves one model: the one it holds, unless named.
DEFAULT_MODELS: list[str] = []

# Mixed realistic inputs: plain items, appointments with relative dates,
# recurrences, commands, combinations, and a question (router test).
TEST_INPUTS = [
    "Nach dem Standup Jira-Ticket zum Login-Bug anlegen",
    "Meeting mit Frau Weber Donnerstag 14 Uhr im Raum B12",
    "Idee: Deployment-Skript vereinfachen, dazu erst die Pipeline-Doku lesen",
    "Jeden zweiten Dienstag Team-Retro 15:30",
    "Bis Freitag den Quartalsbericht fertigstellen, hohe Prio",
    "Notiz: Der Staging-Server heißt jetzt stage-eu-2, Zugang über das VPN-Profil 'Ops'",
    "Ziel: Bis Ende Q3 die Testabdeckung im Backend auf 80 Prozent bringen",
    "Morgen 9 Uhr Zahnarzt, danach Einzelgespräch mit Chef 11:30",
    "Die Aufgabe zum Quartalsbericht auf nächsten Mittwoch verschieben",
    "Login-Bug-Ticket erledigt und die Retro-Serie löschen",
    "Das Meeting mit Weber umbenennen in 'Budget-Review Weber' und mit dem Quartalsbericht verknüpfen",
    "Was steht nächste Woche alles an?",
    "Standup-Notizen: Max übernimmt das Refactoring, Release verschiebt sich auf KW 34, ich soll die Migrationsskripte reviewen",
    "Erinnerung: jeden Monat am ersten Montag die Zeiterfassung abschicken",
]


# Marks "category not checked"; None means "expected: no category".
CATEGORY_UNCHECKED = "<unchecked>"


@dataclass
class QuickCase:
    """One input plus what a usable model must produce for it."""

    text: str
    router: tuple[bool, bool, bool]  # new_items, commands, question
    items: int | None = None
    types: list[str] = field(default_factory=list)
    due_weekday: str | None = None  # "Thu" — resolved against the table in the prompt
    due_time: str | None = None
    recurrence: str | None = None
    command_actions: list[str] = field(default_factory=list)
    command_due_weekday: str | None = None
    category: str | None = CATEGORY_UNCHECKED  # expected category of the first item, None = no category


# Deliberately covers the cases that actually broke: weekday resolution and
# series handling (see BENCHMARK.md), plus one command and one question so all
# three router branches are exercised.
QUICK_CASES = [
    QuickCase("Nach dem Standup Jira-Ticket zum Login-Bug anlegen",
              router=(True, False, False), items=1, types=["TASK"]),
    QuickCase("Meeting mit Frau Weber Donnerstag 14 Uhr im Raum B12",
              router=(True, False, False), items=1, types=["APPOINTMENT"],
              due_weekday="Thu", due_time="14:00"),
    QuickCase("Jeden zweiten Dienstag Team-Retro 15:30",
              router=(True, False, False), items=1, types=["APPOINTMENT"],
              due_weekday="Tue", due_time="15:30", recurrence="weekly:2"),
    QuickCase("Die Aufgabe zum Quartalsbericht auf nächsten Mittwoch verschieben",
              router=(False, True, False), command_actions=["SET_DUE"], command_due_weekday="Wed"),
    QuickCase("Was steht nächste Woche alles an?", router=(False, False, True)),
    # Category choice from the fixed default list (None = fits none of them).
    QuickCase("Zahnarzttermin für die Kontrolle vereinbaren",
              router=(True, False, False), items=1, category="Gesundheit"),
    QuickCase("Steuererklärung bis Ende Juli beim Finanzamt abgeben",
              router=(True, False, False), items=1, category="Finanzen & Recht"),
    QuickCase("Python-Skript für das nächtliche Backup schreiben",
              router=(True, False, False), items=1, category="Software & IT"),
    QuickCase("Idee: Mit einem lokalen Sprachmodell die Dokumente automatisch zusammenfassen lassen",
              router=(True, False, False), items=1, category="KI"),
    QuickCase("Das Protokoll der Teamsitzung an den Projektleiter schicken",
              router=(True, False, False), items=1, category="Arbeit"),
    QuickCase("Das Buch über die Geschichte der Römer zu Ende lesen",
              router=(True, False, False), items=1, category="Wissen"),  # borderline: Freizeit
    QuickCase("Den Gemeinderat wegen der Verkehrsberuhigung anschreiben",
              router=(True, False, False), items=1, category="Politik & Gesellschaft"),
    QuickCase("Die Waschmaschine entkalken und die Fenster putzen",
              router=(True, False, False), items=1, category="Haushalt & Wohnen"),
    QuickCase("Am Wochenende mit dem Rad den Altmühltal-Radweg fahren",
              router=(True, False, False), items=1, category="Freizeit"),
    QuickCase("Ziel: Mehr Gelassenheit lernen und jeden Abend eine Viertelstunde reflektieren",
              router=(True, False, False), items=1, category="Persönliches"),
    QuickCase("Die Mietnebenkostenabrechnung prüfen und notfalls Widerspruch einlegen",
              router=(True, False, False), items=1, category="Finanzen & Recht"),  # borderline: Haushalt & Wohnen
    QuickCase("Notiz: Der Hausarzt hat montags bis mittwochs bis 18 Uhr geöffnet",
              router=(True, False, False), items=1, category="Gesundheit"),
    QuickCase("Notiz: Der Flügel des Albatros misst bis zu 3,4 Meter",
              router=(True, False, False), items=1, category="Wissen"),  # borderline
    QuickCase("Idee: Ein Neuronales Netz zur Erkennung von Rechnungen trainieren",
              router=(True, False, False), items=1, category="KI"),
    QuickCase("Notiz: 42",
              router=(True, False, False), items=1, category=None),
    QuickCase("Das eine Ding von gestern noch erledigen",
              router=(True, False, False), items=1, category=None),  # borderline: model may pick Persönliches
]


def _weekday_dates(now: datetime) -> dict[str, str]:
    """The very table the prompt hands the model — checking against it is fair."""
    return dict(part.split("=") for part in prompts.upcoming_weekdays(now).split(", "))


def _check_quick(case: QuickCase, now: datetime, route, parsed, commands) -> list[tuple[str, bool, str]]:
    """Returns (label, passed, detail) per expectation."""
    table = _weekday_dates(now)
    results: list[tuple[str, bool, str]] = []
    actual_route = (route.new_items, route.commands, route.question)
    results.append(("router", actual_route == case.router, f"{actual_route} expected {case.router}"))

    if case.items is not None:
        got = len(parsed.items) if parsed else 0
        results.append((f"{case.items} entry/entries", got == case.items, f"got {got}"))
    if case.types and parsed:
        got_types = [i.type for i in parsed.items]
        results.append((f"type {case.types}", got_types == case.types, f"got {got_types}"))
    if case.due_weekday and parsed and parsed.items:
        expected = table[case.due_weekday]
        got = parsed.items[0].due_date
        results.append((f"due {case.due_weekday}={expected}", got == expected, f"got {got}"))
    if case.due_time and parsed and parsed.items:
        got = parsed.items[0].due_time
        results.append((f"time {case.due_time}", got == case.due_time, f"got {got}"))
    if case.recurrence is not None and parsed and parsed.items:
        got = parsed.items[0].recurrence
        results.append((f"recurrence {case.recurrence}", got == case.recurrence, f"got {got}"))
    if case.category != CATEGORY_UNCHECKED and parsed and parsed.items:
        got = parsed.items[0].category
        results.append((f"category {case.category}", got == case.category, f"got {got}"))
    if case.command_actions and commands:
        got = [c.action for c in commands.commands]
        results.append((f"command {case.command_actions}", got == case.command_actions, f"got {got}"))
    if case.command_due_weekday and commands and commands.commands:
        expected = table[case.command_due_weekday]
        got = commands.commands[0].due_date
        results.append((f"command due {expected}", got == expected, f"got {got}"))
    return results


# The cases expect the German default list (i18n taxonomy.categories.default).
# Pinned here, so a changed list or interface language cannot fail a case the
# model got right.
BENCH_CATEGORIES = (
    "Arbeit", "Software & IT", "KI", "Gesundheit", "Wissen", "Politik & Gesellschaft",
    "Finanzen & Recht", "Haushalt & Wohnen", "Freizeit", "Persönliches",
)


def _parse_items(client: LlmClient, user: str, model: str):
    """The parse call as the pipeline makes it: the category list in the
    message, the schema restricted to it (pipeline.Pipeline._parse_items)."""
    categories = list(BENCH_CATEGORIES)
    user = "Categories: " + ", ".join(categories) + "\n" + user
    return client.structured(
        "bench_parse_items", prompts.load("parse_items"), user, parsed_items_schema(categories), model
    )


def run_quick(client: LlmClient, model: str, report: list[str]) -> tuple[int, int, float]:
    report.append(f"\n## {model} (quick)\n")
    passed = total = 0
    elapsed_total = 0.0
    for index, case in enumerate(QUICK_CASES, 1):
        now = datetime.now()
        user = f"{prompts.current_date_line(now)}\nInput: {case.text}"
        started = time.monotonic()
        parsed = commands = None
        try:
            route = client.structured(
                "bench_router", prompts.load("router", with_language_rule=False), user, RouterResult, model
            )
            if route.new_items or not (route.commands or route.question):
                parsed = _parse_items(client, user, model)
            if route.commands:
                commands = client.structured(
                    "bench_parse_commands", prompts.load("parse_commands"), user, ParsedCommands, model
                )
            checks = _check_quick(case, now, route, parsed, commands)
        except Exception as e:  # noqa: BLE001 — a failing model must show up as a failure, not a crash
            checks = [("call succeeded", False, f"{type(e).__name__}: {e}")]
        elapsed = time.monotonic() - started
        elapsed_total += elapsed

        case_passed = sum(1 for _, ok, _ in checks if ok)
        passed += case_passed
        total += len(checks)
        status = "OK" if case_passed == len(checks) else "FAIL"
        report.append(f"### {index}. `{case.text}` — {status} ({case_passed}/{len(checks)}, {elapsed:.1f} s)\n")
        for label, ok, detail in checks:
            report.append(f"- {'x' if ok else ' '} {label} — {detail}")
        report.append("")
        print(f"  {index}/{len(QUICK_CASES)} {status} {case_passed}/{len(checks)} ({elapsed:.0f}s)", flush=True)

    report.append(f"**Summary {model}**: {passed}/{total} checks passed, {elapsed_total:.0f} s total\n")
    return passed, total, elapsed_total


def run_model(client: LlmClient, model: str, report: list[str]) -> None:
    report.append(f"\n## {model}\n")
    totals = {"time": 0.0, "failures": 0}
    for i, text in enumerate(TEST_INPUTS, 1):
        now = datetime.now()
        user = f"{prompts.current_date_line(now)}\nInput: {text}"
        report.append(f"### {i}. `{text}`\n")
        started = time.monotonic()
        try:
            route = client.structured(
                "bench_router", prompts.load("router", with_language_rule=False), user, RouterResult, model
            )
            report.append(
                f"- Router: new_items={route.new_items} commands={route.commands} question={route.question}"
            )
            if route.new_items or not (route.commands or route.question):
                parsed = _parse_items(client, user, model)
                report.append(f"- Items:\n```json\n{parsed.model_dump_json(indent=2, exclude_none=True)}\n```")
            if route.commands:
                parsed = client.structured(
                    "bench_parse_commands", prompts.load("parse_commands"), user, ParsedCommands, model
                )
                report.append(
                    f"- Commands:\n```json\n{parsed.model_dump_json(indent=2, exclude_none=True)}\n```"
                )
        except (SchemaValidationFailed, Exception) as e:  # noqa: BLE001
            totals["failures"] += 1
            report.append(f"- **FAILED**: {type(e).__name__}: {e}")
        elapsed = time.monotonic() - started
        totals["time"] += elapsed
        report.append(f"- Duration: {elapsed:.1f} s\n")
    report.append(
        f"**Summary {model}**: total {totals['time']:.0f} s "
        f"({totals['time'] / len(TEST_INPUTS):.1f} s/input), failures: {totals['failures']}\n"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", default=[], help=f"default: {' '.join(DEFAULT_MODELS)}")
    parser.add_argument("--quick", action="store_true", help="21 inputs with automatic checks (~2 min per model)")
    parser.add_argument("--out", type=Path, help="report path (default: BENCHMARK.md / BENCHMARK-quick.md)")
    args = parser.parse_args()
    models = [m for m in args.models if m] or DEFAULT_MODELS or [colibri.served_model()]

    # inference_log writes go to a throwaway DB, never the real one
    init_db(f"sqlite:///{tempfile.mkstemp(suffix='.db')[1]}")
    client = colibri.client()
    root = Path(__file__).resolve().parent.parent

    if args.quick:
        report = [
            "# Parse benchmark (quick)",
            f"\nDate: {datetime.now():%Y-%m-%d %H:%M} — models: {', '.join(models)}",
            f"\n{len(QUICK_CASES)} inputs, expectations checked automatically. This is a smoke test:",
            "it catches a model that cannot do the job at all, but says NOTHING about German",
            "wording quality — that still needs a full run.",
        ]
        scores = []
        for model in models:
            print(f"Quick benchmark {model} ...", flush=True)
            passed, total, elapsed = run_quick(client, model, report)
            scores.append((model, passed, total, elapsed))
        report.insert(5, "\n| Model | Checks | Time |\n|---|---|---|")
        for i, (model, passed, total, elapsed) in enumerate(scores):
            report.insert(6 + i, f"| {model} | {passed}/{total} | {elapsed:.0f} s |")
        out = args.out or root / "BENCHMARK-quick.md"  # never clobber the full baseline
    else:
        report = [
            "# Parse benchmark",
            f"\nDate: {datetime.now():%Y-%m-%d %H:%M} — models: {', '.join(models)}",
            f"\n{len(TEST_INPUTS)} German test inputs (items, commands, mixed, question).",
            "\nAssess manually: correct types/dates/recurrences, German quality of titles/reasons,",
            "router accuracy, schema failures. Then set the default model in Settings.",
        ]
        for model in models:
            print(f"Benchmarking {model} ...", flush=True)
            run_model(client, model, report)
        out = args.out or root / "BENCHMARK.md"

    out.write_text("\n".join(report), encoding="utf-8")
    print(f"Report written to {out}")
    if args.quick:
        for model, passed, total, elapsed in scores:
            print(f"  {model}: {passed}/{total} checks, {elapsed:.0f} s")


if __name__ == "__main__":
    main()
