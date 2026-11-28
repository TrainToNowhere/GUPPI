"""Model benchmark for plan drafts (services/plan_draft.py).

A pool of open entries (the candidates) and one appointment per plan period
are seeded into a throwaway database; for each plan kind the real draft path
— prompt, schema, clamping — runs against the local model (colibri). The model's
raw answer is checked automatically: does every step point at an offered
entry, are the dates valid and inside the plan period, does a day plan have
time blocks, does no timed step overlap an appointment. Like the quick parse
benchmark this is a smoke test: it catches a model that cannot do the job, it
does not judge whether the plan is a good one — read the report for that.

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
from guppi.db.models import ItemType, PlanKind, Priority
from guppi.llm import colibri
from guppi.llm.client import LlmClient
from guppi.services import items as items_service
from guppi.services import plan_draft, planner, settings

# colibri serves one model: the one it holds, unless named.
DEFAULT_MODELS: list[str] = []
MIN_STEPS = 1
MAX_STEPS = 30


@dataclass
class Case:
    kind: PlanKind
    title: str
    # Plan period relative to the benchmark's "now" (start offset, length).
    start: timedelta
    length: timedelta


CASES = [
    Case(PlanKind.DAY, "Freitag", timedelta(days=1), timedelta(hours=23, minutes=59)),
    Case(PlanKind.WEEK, "Umzugswoche", timedelta(days=3), timedelta(days=6, hours=23, minutes=59)),
    Case(PlanKind.MONTH, "Release 2.0", timedelta(days=14), timedelta(days=30)),
    Case(PlanKind.YEAR, "2027", timedelta(days=49), timedelta(days=364)),
    Case(PlanKind.PROJECT, "Gartenhaus", timedelta(days=7), timedelta(days=120)),
]

# The open entries the model chooses from: (type, title, priority, due in days from now).
POOL = [
    (ItemType.TASK, "Angebot für die Stadtwerke fertig machen", Priority.HIGH, 4),
    (ItemType.TASK, "Code-Review für das Release", Priority.HIGH, 20),
    (ItemType.TASK, "Steuererklärung abgeben", Priority.MEDIUM, 150),
    (ItemType.TASK, "Internet ummelden", Priority.MEDIUM, 6),
    (ItemType.TASK, "Kartons besorgen", None, None),
    (ItemType.TASK, "Küche packen", None, None),
    (ItemType.TASK, "Helfer für den Umzug organisieren", Priority.LOW, None),
    (ItemType.IDEA, "Balkon bepflanzen", None, None),
    (ItemType.GOAL, "Halbmarathon im Herbst laufen", Priority.MEDIUM, 300),
    (ItemType.GOAL, "Englisch auf C1 bringen", Priority.LOW, None),
    (ItemType.TASK, "Genehmigung für das Gartenhaus klären", Priority.HIGH, 30),
    (ItemType.SHOPPING_ITEM, "Bausatz bestellen", None, None),
]


def seed_candidates(now: datetime) -> list[int]:
    """Create the pool; returns the ids."""
    return [
        items_service.create(
            type=type_, title=title, priority=priority,
            due_at=(now + timedelta(days=days)).replace(hour=0, minute=0) if days is not None else None,
        ).id
        for type_, title, priority, days in POOL
    ]


def seed_appointment(start: datetime) -> tuple[datetime, datetime]:
    """One two-hour appointment at 10:00 on the first day of the period."""
    begin = start.replace(hour=10, minute=0)
    end = begin + timedelta(hours=2)
    items_service.create(type=ItemType.APPOINTMENT, title="Termin beim Steuerberater", due_at=begin, end_at=end)
    return begin, end


def _parse_date(value: str | None) -> date | None:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def _moment(day: str | None, clock: str | None) -> datetime | None:
    parsed = _parse_date(day)
    try:
        return datetime.combine(parsed, datetime.strptime((clock or "").strip(), "%H:%M").time()) if parsed else None
    except ValueError:
        return None


def assess(
    case: Case,
    start: datetime,
    end: datetime,
    result,
    candidate_ids: list[int],
    busy: list[tuple[datetime, datetime]],
) -> list[tuple[str, bool, str]]:
    """Checks on the model's raw answer, before the app clamps anything."""
    steps = result.steps
    checks: list[tuple[str, bool, str]] = [
        (f"{MIN_STEPS}–{MAX_STEPS} steps", MIN_STEPS <= len(steps) <= MAX_STEPS, f"{len(steps)} steps"),
    ]
    foreign = [str(step.item) for step in steps if step.item not in candidate_ids]
    checks.append(("only candidate ids", not foreign, ", ".join(foreign[:3])))
    picked = [step.item for step in steps]
    repeated = [str(i) for i in set(picked) if picked.count(i) > 1]
    checks.append(("no entry twice", not repeated, ", ".join(repeated[:3])))
    raw_dates = [value for step in steps for value in (step.start_date, step.end_date) if value]
    bad = [value for value in raw_dates if _parse_date(value) is None]
    checks.append(("dates are YYYY-MM-DD", not bad, ", ".join(bad[:3])))
    outside = [
        value for value in raw_dates
        if (parsed := _parse_date(value)) is not None and not start.date() <= parsed <= end.date()
    ]
    checks.append(("dates inside the period", not outside, ", ".join(outside[:3])))
    undated = [str(step.item) for step in steps if not step.end_date and not step.start_date]
    checks.append(("every step dated", not undated, ", ".join(undated[:3])))
    # Only a step with times has a span that can collide; a date-only step is a day, not a block.
    clashing = []
    for step in steps:
        if not (step.start_time and step.end_time):
            continue
        begin = _moment(step.start_date or step.end_date, step.start_time)
        finish = _moment(step.end_date, step.end_time)
        if begin and finish and any(begin < b_end and b_start < finish for b_start, b_end in busy):
            clashing.append(str(step.item))
    checks.append(("no step inside an appointment", not clashing, ", ".join(clashing[:3])))
    if case.kind is PlanKind.DAY:
        untimed = [str(step.item) for step in steps if not (step.start_time and step.end_time)]
        checks.append(("day plan has time blocks", not untimed, ", ".join(untimed[:3])))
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
    candidate_ids = seed_candidates(now)
    for case in CASES:
        start = (now + case.start).replace(hour=0, minute=0)
        end = start + case.length
        busy = [seed_appointment(start)]
        plan = planner.create_plan(case.title, case.kind, start, end)
        draft = plan_draft.queue(plan.id)
        recording = _Recording(client)
        started = time.monotonic()
        report.append(f"### {case.kind.value} — {case.title}\n\n> {len(candidate_ids)} candidates, 1 appointment\n")
        try:
            plan_draft.run(recording, draft.id, now=now)
            checks = assess(case, start, end, recording.last, candidate_ids, busy)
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
    models = [m for m in args.models if m] or DEFAULT_MODELS or [colibri.served_model()]

    # Plans, drafts and the inference log go to a throwaway DB, never the real one.
    init_db(f"sqlite:///{tempfile.mkstemp(suffix='.db')[1]}")
    client = colibri.client()
    now = datetime.now().replace(second=0, microsecond=0)

    report = [
        "# Plan draft benchmark",
        f"\nDate: {now:%Y-%m-%d %H:%M} — models: {', '.join(models)}",
        f"\n{len(CASES)} plans, one per plan kind, drafted from {len(POOL)} candidates. Checks the raw answer only; whether the plan is",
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
