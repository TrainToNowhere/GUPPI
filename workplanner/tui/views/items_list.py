"""Generic list for one item type (tasks, ideas, goals, notes).

Mirrors ui/views/items_list.py: done state, priority flag, category/due/tags
subtitle, archive. Keyboard-driven instead of checkbox-and-mouse.
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import ListItem, ListView, Static

from workplanner.db.models import Item, ItemType, Priority
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.tui.screens.item_dialog import ItemDialog
from workplanner.ui.format import due_label

PRIORITY_MARKS = {
    Priority.HIGH: "[red]⚑[/red] ",
    Priority.MEDIUM: "[yellow]⚑[/yellow] ",
    Priority.LOW: "[dim]⚑[/dim] ",
}

# Tasks, ideas and goals are one kind of list; only a note is not ticked off.
DONE_TYPES = (ItemType.TASK, ItemType.IDEA, ItemType.GOAL)


def item_line(item: Item) -> str:
    """One row: status box, priority flag, title, then the details line."""
    mark = PRIORITY_MARKS.get(item.priority, "") if item.priority else ""
    box = ("[green][x][/green] " if item.done else "[ ] ") if item.type in DONE_TYPES else ""
    title = f"[strike dim]{item.title}[/strike dim]" if item.done else f"[b]{item.title}[/b]"

    parts = [p for p in (item.category, due_label(item.due_at, get_language())) if p]
    if item.tags:
        parts.append(" ".join(f"#{tag}" for tag in item.tags))
    details = f"\n    [dim]{' · '.join(parts)}[/dim]" if parts else ""
    return f"{box}{mark}{title}{details}"


class ItemRow(ListItem):
    def __init__(self, item: Item) -> None:
        super().__init__(Static(item_line(item)))
        self.item_id = item.id


class ItemsListView(Vertical):
    BINDINGS = [
        ("enter", "edit", t("item.edit")),
        ("space", "toggle_done", t("item.done")),
        ("a", "archive", t("item.archive")),
        ("n", "new", t("item.new")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self, item_type: ItemType, view_id: str) -> None:
        super().__init__(id=view_id)
        self.item_type = item_type

    def compose(self) -> ComposeResult:
        yield ListView(id=f"{self.id}-list")
        yield Static(t("list.empty"), classes="empty hidden", id=f"{self.id}-empty")

    async def on_mount(self) -> None:
        await self.refresh_view()

    @property
    def list_view(self) -> ListView:
        return self.query_one(f"#{self.id}-list", ListView)

    async def refresh_view(self) -> None:
        index = self.list_view.index
        items = items_service.list_active(self.item_type)
        await self.list_view.clear()
        await self.list_view.extend([ItemRow(item) for item in items])
        self.query_one(f"#{self.id}-empty").set_class(bool(items), "hidden")
        self.list_view.set_class(not items, "hidden")
        # clear() drops the highlight; without restoring it the row actions
        # (done/archive/edit) would have nothing to act on.
        if items:
            self.list_view.index = min(index or 0, len(items) - 1)

    def focus_list(self) -> None:
        self.list_view.focus()

    # --- actions -----------------------------------------------------------

    def _selected_id(self) -> int | None:
        row = self.list_view.highlighted_child
        return getattr(row, "item_id", None) if row is not None else None

    async def _reload(self, saved: bool | None = None) -> None:
        await self.refresh_view()

    def action_new(self) -> None:
        self.app.push_screen(ItemDialog(default_type=self.item_type), lambda saved: self.run_worker(self._reload()))

    def action_edit(self) -> None:
        item_id = self._selected_id()
        if item_id is None:
            return
        item = items_service.get(item_id)
        if item is not None:
            self.app.push_screen(ItemDialog(item=item), lambda saved: self.run_worker(self._reload()))

    async def action_toggle_done(self) -> None:
        item_id = self._selected_id()
        if item_id is None:
            return
        item = items_service.get(item_id)
        if item is None or item.type not in DONE_TYPES:
            return
        items_service.set_done(item_id, not item.done)
        await self.refresh_view()

    async def action_archive(self) -> None:
        item_id = self._selected_id()
        if item_id is None:
            return
        items_service.archive(item_id)
        await self.refresh_view()
        self.notify(t("item.archived"))

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        event.stop()
        self.action_edit()
