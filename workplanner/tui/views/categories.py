"""Categories with item counts, drilling down into a category's entries.

Two levels in one view, as in the GUI: the list of categories, and the entries
of the selected one. Backspace goes back up (Escape is the app-wide "back to
sidebar", so it cannot mean two things here).
"""

from __future__ import annotations

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import ListItem, ListView, Static

from workplanner.db.models import Item
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.tui.screens.item_dialog import ItemDialog
from workplanner.ui.format import due_label


class CategoryRow(ListItem):
    def __init__(self, category: str, count: int) -> None:
        super().__init__(Static(f" {category}  [dim]({count})[/dim]"))
        self.category = category
        self.item_id = None


class EntryRow(ListItem):
    def __init__(self, item: Item) -> None:
        parts = [p for p in (t(f"item.type.{item.type.value}"), due_label(item.due_at, get_language())) if p]
        super().__init__(Static(f"[b]{item.title}[/b]\n    [dim]{' · '.join(parts)}[/dim]"))
        self.category = None
        self.item_id = item.id


class CategoriesView(Vertical):
    BINDINGS = [
        ("enter", "open", t("action.open")),
        ("backspace", "back", t("action.back")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self) -> None:
        super().__init__(id="categories-view")
        self.selected: str | None = None  # None → category list, else → its entries

    def compose(self) -> ComposeResult:
        yield Static("", id="category-header", classes="section hidden")
        yield ListView(id="categories")
        yield Static(t("list.empty"), id="categories-empty", classes="empty hidden")

    async def on_mount(self) -> None:
        await self.refresh_view()

    def focus_list(self) -> None:
        self.query_one("#categories", ListView).focus()

    async def refresh_view(self) -> None:
        view = self.query_one("#categories", ListView)
        header = self.query_one("#category-header", Static)
        await view.clear()

        if self.selected is None:
            header.add_class("hidden")
            rows: list[ListItem] = [CategoryRow(c, n) for c, n in items_service.categories_with_counts()]
        else:
            header.update(f"{self.selected}  [dim]— {t('action.back')}: backspace[/dim]")
            header.remove_class("hidden")
            rows = [EntryRow(item) for item in items_service.list_by_category(self.selected)]

        await view.extend(rows)
        self.query_one("#categories-empty").set_class(bool(rows), "hidden")
        view.set_class(not rows, "hidden")
        if rows:
            view.index = 0  # clear() drops the highlight the row actions need

    # --- actions -----------------------------------------------------------

    async def _reload(self) -> None:
        await self.refresh_view()

    async def action_open(self) -> None:
        row = self.query_one("#categories", ListView).highlighted_child
        if row is None:
            return
        if getattr(row, "category", None) is not None:
            self.selected = row.category
            await self.refresh_view()
            return
        item = items_service.get(row.item_id) if row.item_id else None
        if item is not None:
            self.app.push_screen(ItemDialog(item=item), lambda saved: self.run_worker(self._reload()))

    async def action_back(self) -> None:
        if self.selected is not None:
            self.selected = None
            await self.refresh_view()

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        event.stop()
        await self.action_open()
