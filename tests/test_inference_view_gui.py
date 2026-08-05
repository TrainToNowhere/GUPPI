"""The inference board and the long names it has to survive.

A model name from Hugging Face is one unbreakable token
("hf.co/bartowski/Qwen_Qwen3.6-35B-A3B-GGUF:Q4_K_M") — there is no space to
wrap it at, so without a limit it runs out of its card and takes the columns
next to it along. Every free-text cell is clipped to one line and keeps the
full value in its tooltip.
"""

from __future__ import annotations

from datetime import datetime

import flet as ft
import pytest

from mindunload.db.engine import session
from mindunload.db.models import InferenceLog
from mindunload.ui.views.inference_view import InferenceView

LONG_MODEL = "hf.co/bartowski/Qwen_Qwen3.6-35B-A3B-GGUF:Q4_K_M"


class FakePage:
    def __init__(self) -> None:
        self.overlay: list = []

    def update(self) -> None:
        pass


@pytest.fixture
def board() -> InferenceView:
    with session() as s:
        for feature in ("meeting_notes", "capture_parse"):
            s.add(
                InferenceLog(
                    feature=feature,
                    model=LONG_MODEL,
                    duration_ms=2400,
                    prompt_tokens=900,
                    output_tokens=300,
                    validation_retries=0,
                    created_at=datetime.now(),
                )
            )
    view = InferenceView(FakePage())
    view.refresh()
    return view


def _texts(controls) -> list[ft.Text]:
    found: list[ft.Text] = []
    for control in controls:
        if isinstance(control, ft.Text):
            found.append(control)
        for attribute in ("controls", "content"):
            child = getattr(control, attribute, None)
            if isinstance(child, list):
                found += _texts(child)
            elif isinstance(child, ft.Control):
                found += _texts([child])
    return found


def _showing(view: InferenceView, value: str) -> list[ft.Text]:
    return [text for text in _texts(view.body.controls) if text.value == value]


def test_the_board_renders_with_a_model_name_nothing_can_wrap(board):
    assert _showing(board, LONG_MODEL)  # table and recent list both name it


def test_every_cell_showing_the_model_is_clipped_to_one_line(board):
    for cell in _showing(board, LONG_MODEL):
        assert cell.max_lines == 1
        assert cell.overflow == ft.TextOverflow.ELLIPSIS


def test_the_clipped_name_stays_readable_in_the_tooltip(board):
    """Clipping must not lose what was measured — it is one hover away."""
    for cell in _showing(board, LONG_MODEL):
        assert cell.tooltip == LONG_MODEL


def test_the_feature_of_a_request_is_clipped_too(board):
    cells = _showing(board, "meeting_notes")

    assert cells
    for cell in cells:
        assert cell.max_lines == 1
        assert cell.overflow == ft.TextOverflow.ELLIPSIS


def test_an_empty_log_still_gives_a_board():
    view = InferenceView(FakePage())
    view.refresh()

    assert view.body.controls  # the empty state, not a traceback
