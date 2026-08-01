"""One view for every item type (tasks, ideas, goals, notes).

Mirrors ui/views/items_list.py down to its rules, because the two frontends
show the same lists: one shape for all four types, the four filters each
carrying their own count, "Erledigt" as an archive rather than a window (a
ticked-off entry stays in its tab until it is archived, so the list asks with
`keep_done=True`), done entries sunk to the bottom with the most recent first,
and the row's meta line saying when the entry was written — or, for a note,
when it was last touched.

Each type keeps only what it really has of its own: ideas the action that turns
a raw idea into a task, notes the absence of a status box — a note is never
"done". Keyboard-driven instead of checkbox-and-mouse: the filters are buttons
you can click, but `f` cycles them without leaving the list.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime

from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Button, ListItem, ListView, Static

from mindunload.db.models import Item, ItemType, Priority
from mindunload.i18n import get_language, t
from mindunload.services import items as items_service
from mindunload.tui.screens.item_dialog import ItemDialog
from mindunload.ui.format import due_label

PRIORITY_MARKS = {
    Priority.HIGH: "[red]⚑[/red] ",
    Priority.MEDIUM: "[yellow]⚑[/yellow] ",
    Priority.LOW: "[dim]⚑[/dim] ",
}

# Tasks, ideas and goals are one kind of list; only a note is not ticked off.
DONE_TYPES = (ItemType.TASK, ItemType.IDEA, ItemType.GOAL)

FILTERS = ("open", "today", "done", "all")

SUBTITLE_KEY = {
    ItemType.TASK: "tasks.subtitle",
    ItemType.IDEA: "ideas.subtitle",
    ItemType.GOAL: "goals.subtitle",
    ItemType.NOTE: "wiki.subtitle",
}


def _short_date(value: datetime | None) -> str:
    return value.strftime("%d.%m.%Y") if value else "–"


def item_line(item: Item) -> str:
    """One row: status box, priority flag, title, then the details line."""
    mark = PRIORITY_MARKS.get(item.priority, "") if item.priority else ""
    box = ("[green][x][/green] " if item.done else "[ ] ") if item.type in DONE_TYPES else ""
    title = f"[strike dim]{item.title}[/strike dim]" if item.done else f"[b]{item.title}[/b]"

    parts = [p for p in (item.category, due_label(item.due_at, get_language())) if p]
    # When an entry was written is part of what it is — a two-week-old idea
    # reads differently from this morning's. A note says when it was last
    # touched instead: a wiki page is worth what its last edit is worth.
    if item.type is ItemType.NOTE:
        parts.append(t("wiki.updated", date=_short_date(item.updated_at)))
    else:
        parts.append(t("item.created", date=_short_date(item.created_at)))
    if item.done and item.done_at is not None:
        parts.append(t("item.done_at", date=_short_date(item.done_at)))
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
        ("f", "cycle_filter", t("action.filter")),
        ("c", "to_task", t("ideas.to_task")),
        ("a", "archive", t("item.archive")),
        ("n", "new", t("item.new")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self, item_type: ItemType, view_id: str) -> None:
        super().__init__(id=view_id)
        self.item_type = item_type
        self.subtitle = t(SUBTITLE_KEY[item_type])
        self.filter = "open"  # open | today | done | all — a note has none
        self.query = ""
        # Rebuilding means clearing the list and filling it again; two refreshes
        # interleaved (mount, view switch, the outbox worker) would leave every
        # entry on screen twice.
        self._rebuilding = asyncio.Lock()

    def compose(self) -> ComposeResult:
        # A note is never done and has no due date, so the four filters would
        # all say the same thing — the GUI leaves them out there too.
        classes = "filters" + ("" if self.item_type is not ItemType.NOTE else " hidden")
        yield Horizontal(
            *[
                Button(t(f"tasks.filter.{key}", n=0), id=f"{self.id}-filter-{key}", compact=True)
                for key in FILTERS
            ],
            id=f"{self.id}-filters",
            classes=classes,
        )
        yield ListView(id=f"{self.id}-list")
        yield Static(t("list.empty"), classes="empty hidden", id=f"{self.id}-empty")

    async def on_mount(self) -> None:
        await self.refresh_view()

    @property
    def list_view(self) -> ListView:
        return self.query_one(f"#{self.id}-list", ListView)

    # --- data ---------------------------------------------------------------

    def _all(self) -> list[Item]:
        # keep_done: what is ticked off stays in its tab. The 24 h Ausblendregel
        # answers "what still needs attention", which the four filters already
        # do — it must not also decide how long you may look back.
        return items_service.list_active(self.item_type, keep_done=True)

    @staticmethod
    def _filtered(items: list[Item], key: str) -> list[Item]:
        """One filter rule for every list, so the four mean the same thing in
        Aufgaben, Ideen and Zielen."""
        if key == "open":
            return [i for i in items if not i.done]
        if key == "done":
            return [i for i in items if i.done]
        if key == "today":
            # Only what is still owed: a task ticked off last Tuesday is not
            # "heute fällig", however long it stays in the tab.
            today = date.today()
            return [i for i in items if not i.done and i.due_at and i.due_at.date() <= today]
        return items

    @staticmethod
    def _sorted(items: list[Item]) -> list[Item]:
        """Open entries keep the query's order; done ones sink to the bottom,
        most recently finished first — an archive is read backwards."""
        done = [i for i in items if i.done]
        done.sort(key=lambda i: i.done_at or i.updated_at, reverse=True)
        return [i for i in items if not i.done] + done

    def _items(self, all_items: list[Item]) -> list[Item]:
        items = self._sorted(self._filtered(all_items, self.filter))
        if self.query:
            needle = self.query.casefold()
            items = [
                i
                for i in items
                if needle in i.title.casefold()
                or needle in (i.category or "").casefold()
                or any(needle in tag.casefold() for tag in i.tags)
            ]
        return items

    async def refresh_view(self) -> None:
        async with self._rebuilding:
            index = self.list_view.index
            all_items = self._all()
            items = self._items(all_items)
            self._render_filters(all_items)
            await self.list_view.clear()
            await self.list_view.extend([ItemRow(item) for item in items])
            self.query_one(f"#{self.id}-empty").set_class(bool(items), "hidden")
            self.list_view.set_class(not items, "hidden")
            # clear() drops the highlight; without restoring it the row actions
            # (done/archive/edit) would have nothing to act on.
            if items:
                self.list_view.index = min(index or 0, len(items) - 1)
                # Ticking off the last open entry hides the list, and hiding the
                # focused widget leaves the screen with no focus at all — the
                # keyboard would be dead until the sidebar was reached again.
                # Only the view on screen may pick the focus back up, and only
                # while nothing else holds it, so it never steals one.
                active = getattr(self.app, "_active_view", None)
                if active is not None and active() is self and self.screen.focused is None:
                    self.list_view.focus()

    def _render_filters(self, all_items: list[Item]) -> None:
        """Every filter carries its count, not just the active one: "Erledigt"
        with no number next to "Offen (5)" reads as a different kind of thing.
        Counted before the search, so they stay the shape of the list rather
        than of the query."""
        for key in FILTERS:
            button = self.query_one(f"#{self.id}-filter-{key}", Button)
            button.label = t(f"tasks.filter.{key}", n=len(self._filtered(all_items, key)))
            button.variant = "primary" if key == self.filter else "default"

    def focus_list(self) -> None:
        self.list_view.focus()

    def apply_search(self, query: str) -> None:
        self.query = query.strip()
        self.run_worker(self.refresh_view())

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

    async def action_to_task(self) -> None:
        """An idea becomes a task in place — the entry keeps its history."""
        item_id = self._selected_id()
        if self.item_type is not ItemType.IDEA or item_id is None:
            return
        items_service.update(item_id, type=ItemType.TASK)
        await self.refresh_view()
        self.notify(t("ideas.converted"))

    async def action_cycle_filter(self) -> None:
        if self.item_type is ItemType.NOTE:
            return
        self.filter = FILTERS[(FILTERS.index(self.filter) + 1) % len(FILTERS)]
        await self.refresh_view()

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        prefix = f"{self.id}-filter-"
        if not event.button.id or not event.button.id.startswith(prefix):
            return
        event.stop()
        self.filter = event.button.id[len(prefix):]
        await self.refresh_view()

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        event.stop()
        self.action_edit()
