"""The plan draft benchmark's checker must catch what makes a draft unusable."""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from benchmark_plan_draft import CASES, _Recording, assess, run_model  # noqa: E402
from conftest import FakeLlmClient  # noqa: E402

from guppi.db.models import PlanKind  # noqa: E402
from guppi.llm import schemas  # noqa: E402
from guppi.services import planner  # noqa: E402

START = datetime(2027, 1, 4, 0, 0)
END = datetime(2027, 1, 10, 23, 59)
IDS = [1, 2, 3]
Result = schemas.plan_draft_result(IDS)
WEEK = next(case for case in CASES if case.kind is PlanKind.WEEK)
DAY = next(case for case in CASES if case.kind is PlanKind.DAY)
BUSY = [(datetime(2027, 1, 5, 10, 0), datetime(2027, 1, 5, 12, 0))]


def failed(checks):
    return [label for label, ok, _ in checks if not ok]


def _steps(*steps):
    return Result(steps=list(steps))


def test_a_good_week_plan_passes():
    result = _steps(*({"item": i, "end_date": f"2027-01-0{4 + i}"} for i in IDS))
    assert failed(assess(WEEK, START, END, result, IDS, BUSY)) == []


def test_dates_outside_bad_or_missing_are_caught():
    result = _steps(
        {"item": 1, "end_date": "2026-12-30"},
        {"item": 2, "end_date": "Montag"},
        {"item": 3, "end_date": ""},
    )
    labels = failed(assess(WEEK, START, END, result, IDS, BUSY))
    assert "dates inside the period" in labels
    assert "dates are YYYY-MM-DD" in labels
    assert "every step dated" in labels


def test_no_steps_foreign_and_repeated_ids_are_caught():
    assert "1–30 steps" in failed(assess(WEEK, START, END, _steps(), IDS, BUSY))
    result = _steps({"item": 1, "end_date": "2027-01-05"}, {"item": 1, "end_date": "2027-01-06"})
    labels = failed(assess(WEEK, START, END, result, [2, 3], BUSY))
    assert "only candidate ids" in labels and "no entry twice" in labels


def test_step_inside_an_appointment_is_caught():
    inside = _steps({"item": 1, "start_date": "2027-01-05", "start_time": "11:00",
                     "end_date": "2027-01-05", "end_time": "11:30"})
    assert "no step inside an appointment" in failed(assess(WEEK, START, END, inside, IDS, BUSY))
    after = _steps({"item": 1, "start_date": "2027-01-05", "start_time": "12:00",
                    "end_date": "2027-01-05", "end_time": "13:00"})
    assert "no step inside an appointment" not in failed(assess(WEEK, START, END, after, IDS, BUSY))


def test_day_plan_needs_time_blocks():
    result = _steps(*({"item": i, "start_date": "2027-01-04", "end_date": "2027-01-04"} for i in IDS))
    assert "day plan has time blocks" in failed(assess(DAY, START, END, result, IDS, BUSY))


class _PickingClient(FakeLlmClient):
    """Answers every call with the first two candidates, dated far outside the period."""

    def structured(self, feature, system, user, schema, model):
        self.calls.append((feature, user))
        ids = [c.id for c in planner.candidates()][:2]
        return schema.model_validate({"steps": [{"item": i, "end_date": "2099-01-01"} for i in ids]})


def test_run_model_goes_through_the_real_draft_path():
    client = _PickingClient({})
    report: list[str] = []
    passed, total, _ = run_model(client, "fake-model", datetime(2027, 1, 1, 9, 0), report)
    assert len(client.calls) == len(CASES)
    assert all("Candidates:" in user and "Termin beim Steuerberater" in user for _feature, user in client.calls)
    assert 0 < passed < total  # "dates inside the period" fails for every case
    assert any("✗ dates inside the period" in line for line in report)
    assert not any("✗ only candidate ids" in line for line in report)


def test_recording_keeps_the_answer():
    answer = _steps({"item": 1, "end_date": "2027-01-05"})
    recording = _Recording(FakeLlmClient({"plan_draft": [answer]}))
    assert recording.structured("plan_draft", "", "", Result, "m") is answer
    assert recording.last is answer
