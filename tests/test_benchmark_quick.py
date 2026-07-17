"""The quick benchmark's checker must actually catch the known failures."""

import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from benchmark_parse import QUICK_CASES, _check_quick, _weekday_dates  # noqa: E402

from workplanner.llm.schemas import (  # noqa: E402
    ParsedCommand,
    ParsedCommands,
    ParsedItem,
    ParsedItems,
    RouterResult,
)

NOW = datetime(2026, 7, 17, 9, 0)  # a Friday
RETRO = QUICK_CASES[2]  # "Jeden zweiten Dienstag Team-Retro 15:30"


def passed(checks):
    return [label for label, ok, _ in checks if not ok] == []


def test_expected_dates_come_from_the_table_the_prompt_hands_the_model():
    assert _weekday_dates(NOW)["Tue"] == "2026-07-21"
    assert _weekday_dates(NOW)["Thu"] == "2026-07-23"


def test_correct_series_answer_passes():
    parsed = ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date="2026-07-21",
                                           due_time="15:30", recurrence="weekly:2")])
    checks = _check_quick(RETRO, NOW, RouterResult(new_items=True, commands=False, question=False), parsed, None)
    assert passed(checks)


def test_the_real_qwen3_8b_failure_is_caught():
    """Two entries, monthly_weekday, and a Wednesday date — exactly what was measured."""
    parsed = ParsedItems(items=[
        ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date="2026-07-22", due_time="15:30",
                   recurrence="monthly_weekday"),
        ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date="2026-08-19", due_time="15:30",
                   recurrence="monthly_weekday"),
    ])
    checks = _check_quick(RETRO, NOW, RouterResult(new_items=True, commands=False, question=False), parsed, None)
    failed = [label for label, ok, _ in checks if not ok]
    assert "1 entry/entries" in failed[0]  # split series caught
    assert any("due Tue" in f for f in failed)  # wrong weekday caught
    assert any("recurrence weekly:2" in f for f in failed)  # wrong rule caught


def test_wrong_router_is_caught():
    question = QUICK_CASES[4]
    checks = _check_quick(question, NOW, RouterResult(new_items=True, commands=False, question=False), None, None)
    assert not passed(checks)


def test_command_case_checks_action_and_date():
    command = QUICK_CASES[3]
    good = ParsedCommands(
        commands=[
            ParsedCommand(
                action="SET_DUE", search_terms=["Quartalsbericht"], due_date="2026-07-22", reason="Verschoben."
            )
        ]
    )
    checks = _check_quick(command, NOW, RouterResult(new_items=False, commands=True, question=False), None, good)
    assert passed(checks)


def test_exception_during_a_case_counts_as_a_failed_check():
    checks = [("call succeeded", False, "ResponseError: model not found")]
    assert not passed(checks)
