"""Model benchmark for plan drafts (services/plan_draft.py).

One realistic German request per plan kind goes through the real draft path —
prompt, schema, clamping — against a local Ollama model, on a throwaway
database. The model's raw answer is checked automatically: are the dates
valid and inside the plan period, does a day plan have time blocks, does a
project have phases and milestones. Like the quick parse benchmark this is a
smoke test: it catches a model that cannot do the job, it does not judge
whether the plan is a good one — read the report for that.

Usage:
    python scripts/benchmark_plan_draft.py [model ...]
"""

from __future__ import annotations

import argparse
import tempfile
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from guppi.db.engine import init_db
from guppi.db.models import PlanKind
from guppi.llm.client import OllamaClient
from guppi.llm.schemas import PlanDraftResult
from guppi.services import plan_draft, planner, settings

DEFAULT_MODELS = ["qwen3:8b"]
MIN_STEPS = 3
MAX_STEPS = 30


@dataclass
class Case:
    kind: PlanKind
    title: str
    request: str
    # Plan period relative to the benchmark's "now" (start offset, length).
    start: timedelta
    length: timedelta


CASES = [
    Case(PlanKind.DAY, "Freitag", "Morgen Angebot für die Stadtwerke fertig machen, Mittag mit Anna, "
         "nachmittags zwei Stunden Code-Review und um 17 Uhr zum Sport", timedelta(days=1), timedelta(hours=23, minutes=59)),
    Case(PlanKind.WEEK, "Umzugswoche", "Umzug am Samstag vorbereiten: Kartons besorgen, Küche packen, "
         "Ummeldung, Internet ummelden, Helfer organisieren", timedelta(days=3), timedelta(days=6, hours=23, minutes=59)),
    Case(PlanKind.MONTH, "Release 2.0", "Release 2.0 im nächsten Monat: Feature-Freeze, Testphase, "
         "Doku aktualisieren, Release-Notes, Rollout", timedelta(days=14), timedelta(days=30)),
    Case(PlanKind.YEAR, "2027", "Im nächsten Jahr: Halbmarathon im Herbst laufen, Englisch auf C1 "
         "bringen und die Steuererklärung immer bis Mai erledigen", timedelta(days=49), timedelta(days=364)),
    Case(PlanKind.PROJECT, "Gartenhaus", "Gartenhaus bauen: Genehmigung klären, Fundament, Bausatz bestellen, "
         "Aufbau mit Freunden, Dach decken, Strom legen", timedelta(days=7), timedelta(days=120)),
]


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def assess(case: Case, start: datetime, end: datetime, result: PlanDraftResult) -> list[tuple[str, bool, str]]:
    """Checks on the model's raw answer, before the app clamps anything."""
    steps = result.steps
    checks: list[tuple[str, bool, str]] = [
        (f"{MIN_STEPS}–{MAX_STEPS} steps", MIN_STEPS <= len(steps) <= MAX_STEPS, f"{len(steps)} steps"),
    ]
    raw_dates = [value for step in steps for value in (step.start_date, step.end_date) if value]
    bad = [value for value in raw_dates if _parse_date(value) is None]
    checks.append(("dates are YYYY-MM-DD", not bad, ", ".join(bad[:3])))
    outside = [
        value for value in raw_dates
        if (parsed := _parse_date(value)) is not None and not start.date() <= parsed <= end.date()
    ]
    checks.append(("dates inside the period", not outside, ", ".join(outside[:3])))
    undated = [step.title for step in steps if not step.end_date and not step.start_date]
    checks.append(("every step dated", not undated, ", ".join(undated[:3])))
    forward = [step.title for i, step in enumerate(steps) if step.parent is not None and not 0 <= step.parent < i]
    checks.append(("parents point back", not forward, ", ".join(forward[:3])))
    if case.kind is PlanKind.DAY:
        untimed = [step.title for step in steps if not (step.start_time and step.end_time)]
        checks.append(("day plan has time blocks", not untimed, ", ".join(untimed[:3])))
    if case.kind is PlanKind.PROJECT:
        checks.append(("project has phases", any(step.parent is not None for step in steps), ""))
    if case.kind in (PlanKind.PROJECT, PlanKind.YEAR):
        checks.append(("has a milestone", any(step.milestone for step in steps), ""))
    return checks


class _Recording:
    """Passes calls through to the real client and keeps the last answer."""

    def __init__(self, client):
        self.client = client
        self.last = None

    def structured(self, feature, system, user, schema, model):
        self.last = self.client.structured(feature, system, user, schema, model)
        return self.last


def run_model(client, model: str, now: datetime, report: list[str]) -> tuple[int, int, float]:
    settings.set("model_standard", model)
    passed = total = 0
    elapsed_total = 0.0
    report.append(f"\n## {model}\n")
    for case in CASES:
        start = (now + case.start).replace(hour=0, minute=0)
        end = start + case.length
        plan = planner.create_plan(case.title, case.kind, start, end)
        draft = plan_draft.queue(plan.id, case.request)
        recording = _Recording(client)
        started = time.monotonic()
        report.append(f"### {case.kind.value} — {case.title}\n\n> {case.request}\n")
        try:
            plan_draft.run(recording, draft.id, now=now)
            checks = assess(case, start, end, recording.last)
        except Exception as e:  # noqa: BLE001 — a failed call is a result, not a crash
            checks = [("valid answer", False, f"{type(e).__name__}: {e}")]
        elapsed = time.monotonic() - started
        elapsed_total += elapsed
        for label, ok, detail in checks:
            report.append(f"- {'✓' if ok else '✗'} {label}{f' ({detail})' if detail else ''}")
        passed += sum(1 for _, ok, _ in checks if ok)
        total += len(checks)
        if recording.last is not None:
            report.append(f"\n```json\n{recording.last.model_dump_json(indent=2, exclude_none=True)}\n```")
        report.append(f"- Duration: {elapsed:.1f} s\n")
    return passed, total, elapsed_total


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("models", nargs="*", default=[], help=f"default: {' '.join(DEFAULT_MODELS)}")
    parser.add_argument("--out", type=Path, help="report path (default: BENCHMARK-plan.md)")
    args = parser.parse_args()
    models = args.models or DEFAULT_MODELS

    # Plans, drafts and the inference log go to a throwaway DB, never the real one.
    init_db(f"sqlite:///{tempfile.mkstemp(suffix='.db')[1]}")
    client = OllamaClient(settings.get("ollama_base_url") or "http://localhost:11434")
    now = datetime.now().replace(second=0, microsecond=0)

    report = [
        "# Plan draft benchmark",
        f"\nDate: {now:%Y-%m-%d %H:%M} — models: {', '.join(models)}",
        f"\n{len(CASES)} requests, one per plan kind. Checks the raw answer only; whether the plan is",
        "sensible still needs reading.",
        "\n| Model | Checks | Time |\n|---|---|---|",
    ]
    scores = []
    for model in models:
        print(f"Plan draft benchmark {model} ...", flush=True)
        scores.append((model, *run_model(client, model, now, report)))
    for i, (model, passed, total, elapsed) in enumerate(scores):
        report.insert(5 + i, f"| {model} | {passed}/{total} | {elapsed:.0f} s |")

    out = args.out or Path(__file__).resolve().parent.parent / "BENCHMARK-plan.md"
    out.write_text("\n".join(report), encoding="utf-8")
    print(f"Report written to {out}")
    for model, passed, total, elapsed in scores:
        print(f"  {model}: {passed}/{total} checks, {elapsed:.0f} s")


if __name__ == "__main__":
    main()
