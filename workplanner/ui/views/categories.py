"""Categories overview with item counts."""

from __future__ import annotations

import flet as ft

from workplanner.i18n import t
from workplanner.services import items as items_service


class CategoriesView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.list_view = ft.ListView(expand=True, spacing=6, padding=10)
        self.control = ft.Column([self.list_view], expand=True)

    def refresh(self) -> None:
        rows = items_service.categories_with_counts()
        self.list_view.controls = (
            [
                ft.Card(
                    ft.ListTile(
                        leading=ft.Icon(ft.Icons.FOLDER_OUTLINED),
                        title=ft.Text(category),
                        trailing=ft.Text(str(count)),
                    )
                )
                for category, count in rows
            ]
            if rows
            else [ft.Container(ft.Text(t("list.empty"), italic=True), padding=20)]
        )
        if self.list_view.page is not None:
            self.list_view.update()
