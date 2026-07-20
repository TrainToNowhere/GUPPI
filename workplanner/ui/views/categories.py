"""Categories overview with item counts, drilling down into a category's entries."""

from __future__ import annotations

import flet as ft

from workplanner.db.models import Item
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.ui.format import due_label
from workplanner.ui.item_dialog import ItemDialog


class CategoriesView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.selected: str | None = None  # None → category list, else → its entries
        self.list_view = ft.ListView(expand=True, spacing=6, padding=10)
        self.control = ft.Column([self.list_view], expand=True)

    def refresh(self) -> None:
        if self.selected is None:
            self.list_view.controls = self._category_rows()
        else:
            self.list_view.controls = self._entry_rows(self.selected)
        if self.list_view.page is not None:
            self.list_view.update()

    # --- category list ----------------------------------------------------

    def _category_rows(self) -> list[ft.Control]:
        rows = items_service.categories_with_counts()
        if not rows:
            return [ft.Container(ft.Text(t("list.empty"), italic=True), padding=20)]
        return [
            ft.Card(
                ft.ListTile(
                    leading=ft.Icon(ft.Icons.FOLDER_OUTLINED),
                    title=ft.Text(category),
                    trailing=ft.Text(str(count)),
                    on_click=lambda e, c=category: self._open_category(c),
                )
            )
            for category, count in rows
        ]

    def _open_category(self, category: str) -> None:
        self.selected = category
        self.refresh()

    def _back(self) -> None:
        self.selected = None
        self.refresh()

    # --- entries within a category ---------------------------------------

    def _entry_rows(self, category: str) -> list[ft.Control]:
        header = ft.Container(
            ft.Row(
                [
                    ft.IconButton(ft.Icons.ARROW_BACK, tooltip=t("action.back"), on_click=lambda e: self._back()),
                    ft.Text(category, size=16, weight=ft.FontWeight.BOLD),
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.padding.only(bottom=4),
        )
        items = items_service.list_by_category(category)
        if not items:
            return [header, ft.Container(ft.Text(t("list.empty"), italic=True), padding=20)]
        return [header] + [self._entry_row(item) for item in items]

    def _entry_row(self, item: Item) -> ft.Control:
        lang = get_language()
        subtitle_parts = [p for p in (t(f"item.type.{item.type.value}"), due_label(item.due_at, lang)) if p]
        return ft.Card(
            ft.ListTile(
                title=ft.Text(item.title, weight=ft.FontWeight.W_500),
                subtitle=ft.Text(" · ".join(subtitle_parts)) if subtitle_parts else None,
                on_click=lambda e, item_id=item.id: self._edit(item_id),
            )
        )

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()
