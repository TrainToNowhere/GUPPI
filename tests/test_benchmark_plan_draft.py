"""The plan draft benchmark's checker must catch what makes a draft unusable."""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from benchmark_plan_draft import CASES, _Recording, assess, run_model  # noqa: E402
from conftest import FakeLlmClient  # noqa: E402

from guppi.db.models import PlanKind  # noqa: E402
from guppi.llm.schemas import PlanDraftResult, PlanStep  # noqa: E402

START = datetime(2027, 1, 4, 0, 0)
END = datetime(2027, 1, 10, 23, 59)
WEEK = next(case for case in CASES if case.kind is PlanKind.WEEK)
DAY = next(case for case in CASES if case.kind is PlanKind.DAY)
PROJECT = next(case for case in CASES if case.kind is PlanKind.PROJECT)


def failed(checks):
    return [label for label, ok, _ in checks if not ok]


def _steps(*steps):
    return PlanDraftResult(steps=list(steps))


def test_a_good_week_plan_passes():
    result = _steps(*(PlanStep(title=f"Schritt {i}", end_date=f"2027-01-0{4 + i}") for i in range(3)))
    assert failed(assess(WEEK, START, END, result)) == []


def test_dates_outside_bad_or_missing_are_caught():
    result = _steps(
        PlanStep(title="davor", end_date="2026-12-30"),
        PlanStep(title="kaputt", end_date="Montag"),
        PlanStep(title="ohne", end_date=""),
    )
    labels = failed(assess(WEEK, START, END, result))
    assert "dates inside the period" in labels
    assert "dates are YYYY-MM-DD" in labels
    assert "every step dated" in labels


def test_too_few_steps_and_forward_parent_are_caught():
    result = _steps(PlanStep(title="a", end_date="2027-01-05", parent=1))
    labels = failed(assess(WEEK, START, END, result))
    assert "3–30 steps" in labels
    assert "parents point back" in labels


def test_day_plan_needs_time_blocks():
    result = _steps(*(PlanStep(title=f"Block {i}", start_date="2027-01-04", end_date="2027-01-04") for i in range(3)))
    assert "day plan has time blocks" in failed(assess(DAY, START, END, result))


def test_project_needs_phases_and_a_milestone():
    result = _steps(*(PlanStep(title=f"S {i}", end_date="2027-01-05") for i in range(3)))
    labels = failed(assess(PROJECT, START, END, result))
    assert "project has phases" in labels and "has a milestone" in labels


def test_run_model_goes_through_the_real_draft_path():
    answers = [
        _steps(*(PlanStep(title=f"S {i}", end_date="2099-01-01") for i in range(3)))
        for _ in CASES
    ]
    client = FakeLlmClient({"plan_draft": answers})
    report: list[str] = []
    passed, total, _ = run_model(client, "fake-model", datetime(2027, 1, 1, 9, 0), report)
    assert len(client.calls) == len(CASES)
    assert 0 < passed < total  # "dates inside the period" fails for every case
    assert any("✗ dates inside the period" in line for line in report)


def test_recording_keeps_the_answer():
    answer = _steps(PlanStep(title="x", end_date="2027-01-05"))
    recording = _Recording(FakeLlmClient({"plan_draft": [answer]}))
    assert recording.structured("plan_draft", "", "", PlanDraftResult, "m") is answer
    assert recording.last is answer
