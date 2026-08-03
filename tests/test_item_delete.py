"""An entry can be deleted from where it is open — the GUI dialog.

The week grid draws appointments as blocks with no room for a control of their
own, so the dialog a block opens is where an appointment is deleted; the TUI's
week list has the same action on `a` (tests/test_tui_views.py).
"""

from __future__ import annotations

from datetime import datetime

from mindunload.db.models import ItemType
from mindunload.i18n import t
from mindunload.services import items as items_service
from mindunload.ui.item_dialog import ItemDialog


class FakePage:
    """Just enough page: the dialog only opens, closes and snackbars."""

    def __init__(self) -> None:
        self.closed = []
        self.opened = []

    def close(self, control) -> None:
        self.closed.append(control)

    def open(self, control) -> None:
        self.opened.append(control)


def test_dialog_deletes_an_appointment_and_refreshes_the_view():
    item = items_service.create(
        type=ItemType.APPOINTMENT, title="Zahnarzt", due_at=datetime(2026, 7, 29, 9, 0)
    )
    page = FakePage()
    refreshed = []
    dialog = ItemDialog(page, on_saved=lambda: refreshed.append(True), item=item)

    assert t("item.archive") in [getattr(action, "text", None) for action in dialog.dialog.actions]

    dialog._archive(None)

    assert items_service.list_active(ItemType.APPOINTMENT) == []
    assert items_service.get(item.id).archived_at is not None  # archived, not gone
    assert dialog.dialog in page.closed
    assert refreshed == [True]


def test_a_new_entry_has_nothing_to_delete():
    page = FakePage()
    dialog = ItemDialog(page, on_saved=lambda: None, default_type=ItemType.APPOINTMENT)

    labels = [getattr(action, "text", None) for action in dialog.dialog.actions]
    assert t("item.archive") not in labels
