"""Notes are rendered as Markdown, not as their own source.

A note is where an accepted meeting page lands — a wiki page with a heading per
topic and bullets under it (services/meeting.py). Unfolded in the list it has to
read as that page, not as a wall of "##". What a hand-typed note needs from the
same renderer is that its line breaks survive.
"""

from __future__ import annotations

import flet as ft

from mindunload.db.models import ItemType
from mindunload.services import items as items_service
from mindunload.ui import theme
from mindunload.ui.views.items_list import ItemsListView

PAGE = "# Sprint-Planung\n\n## Budget\n- bleibt bei 40k\n- Anna prüft das Angebot"


class FakePage:
    def __init__(self) -> None:
        self.overlay: list = []

    def update(self) -> None:
        pass


def _unfolded(item_type: ItemType, notes: str | None) -> ItemsListView:
    item = items_service.create(type=item_type, title="Sprint-Planung", notes=notes)
    view = ItemsListView(FakePage(), item_type)
    view.expanded.add(item.id)
    view.refresh()
    return view


def _markdowns(controls) -> list[ft.Markdown]:
    found: list[ft.Markdown] = []
    for control in controls:
        if isinstance(control, ft.Markdown):
            found.append(control)
        for attribute in ("controls", "content"):
            child = getattr(control, attribute, None)
            if isinstance(child, list):
                found += _markdowns(child)
            elif isinstance(child, ft.Control):
                found += _markdowns([child])
    return found


def test_a_filed_meeting_page_is_rendered_as_markdown():
    view = _unfolded(ItemType.NOTE, PAGE)

    rendered = _markdowns(view.body.controls)
    assert [block.value for block in rendered] == [PAGE]


def test_the_notes_of_every_type_get_the_same_treatment():
    """Tasks carry Markdown too — the wiki is not a special case."""
    view = _unfolded(ItemType.TASK, "## Kontext\n- entschieden am Freitag")

    assert _markdowns(view.body.controls)


def test_a_note_without_text_says_so_instead_of_rendering_nothing():
    view = _unfolded(ItemType.NOTE, None)

    assert _markdowns(view.body.controls) == []


def test_hand_typed_line_breaks_survive_the_renderer():
    """CommonMark would fold these two lines into one paragraph."""
    block = theme.markdown("Zeile eins\nZeile zwei")

    assert block.soft_line_break is True
