"""Generic list view for one item type (tasks, appointments, ideas, ...)."""

from __future__ import annotations

import flet as ft

from workplanner.db.models import Item, ItemType, Priority
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.ui.format import due_label
from workplanner.ui.item_dialog import ItemDialog

PRIORITY_COLORS = {
    Priority.HIGH: ft.Colors.RED,
    Priority.MEDIUM: ft.Colors.ORANGE,
    Priority.LOW: ft.Colors.BLUE_GREY,
}


class ItemsListView:
    def __init__(self, page: ft.Page, item_type: ItemType):
        self.page = page
        self.item_type = item_type
        self.list_view = ft.ListView(expand=True, spacing=6, padding=10)
        self.control = ft.Column([self.list_view], expand=True)

    def refresh(self) -> None:
        items = items_service.list_active(self.item_type)
        self.list_view.controls = (
            [self._row(item) for item in items]
            if items
            else [ft.Container(ft.Text(t("list.empty"), italic=True), padding=20)]
        )
        if self.list_view.page is not None:
            self.list_view.update()

    def open_new_dialog(self) -> None:
        ItemDialog(self.page, on_saved=self.refresh, default_type=self.item_type).open()

    def _row(self, item: Item) -> ft.Control:
        lang = get_language()
        subtitle_parts = [p for p in (item.category, due_label(item.due_at, lang)) if p]
        if item.tags:
            subtitle_parts.append(" ".join(f"#{tag}" for tag in item.tags))

        leading: ft.Control | None = None
        if item.type in (ItemType.TASK, ItemType.GOAL):
            leading = ft.Checkbox(
                value=item.done,
                on_change=lambda e, item_id=item.id: self._toggle_done(item_id, e.control.value),
            )
        elif item.priority is not None:
            leading = ft.Icon(ft.Icons.FLAG, color=PRIORITY_COLORS[item.priority], size=18)

        trailing = ft.IconButton(
            ft.Icons.ARCHIVE_OUTLINED,
            tooltip=t("item.archive"),
            on_click=lambda e, item_id=item.id: self._archive(item_id),
        )
        title = ft.Text(
            item.title,
            weight=ft.FontWeight.W_500,
            style=ft.TextStyle(decoration=ft.TextDecoration.LINE_THROUGH) if item.done else None,
        )
        tile = ft.ListTile(
            leading=leading,
            title=title,
            subtitle=ft.Text(" · ".join(subtitle_parts)) if subtitle_parts else None,
            trailing=trailing,
            on_click=lambda e, item_id=item.id: self._edit(item_id),
        )
        if item.priority == Priority.HIGH and item.type in (ItemType.TASK, ItemType.GOAL):
            tile.title = ft.Row([ft.Icon(ft.Icons.FLAG, color=PRIORITY_COLORS[Priority.HIGH], size=16), title])
        return ft.Card(tile)

    def _toggle_done(self, item_id: int, done: bool) -> None:
        items_service.set_done(item_id, done)
        self.refresh()

    def _archive(self, item_id: int) -> None:
        items_service.archive(item_id)
        self.refresh()
        self.page.open(ft.SnackBar(ft.Text(t("item.archived"))))

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()
