"""Categories, built to `mockup/`: a tile per category over a detail table.

Each tile carries the category's total and a chip per item type it contains.
Picking one opens its entries below, typed and with a status column.
"""

from __future__ import annotations

import flet as ft

from workplanner.db.models import Item, ItemType
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.ui import theme
from workplanner.ui.format import due_label
from workplanner.ui.item_dialog import ItemDialog

TILE_WIDTH = 300

# The order type chips appear in on a tile — the same order the sidebar uses.
TYPE_ORDER = [ItemType.TASK, ItemType.APPOINTMENT, ItemType.IDEA, ItemType.GOAL, ItemType.NOTE]

TYPE_LABEL_PLURAL = {
    ItemType.TASK: "categories.count.tasks",
    ItemType.APPOINTMENT: "categories.count.appointments",
    ItemType.IDEA: "categories.count.ideas",
    ItemType.GOAL: "categories.count.goals",
    ItemType.NOTE: "categories.count.notes",
}


class CategoriesView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.selected: str | None = None
        self.query = ""
        self.subtitle = t("categories.subtitle")
        self.body = ft.Column(
            [], spacing=theme.SPACE_4, scroll=ft.ScrollMode.AUTO, expand=True
        )
        self.control = ft.Container(
            self.body,
            padding=ft.padding.only(theme.SPACE_8, 0, theme.SPACE_8, theme.SPACE_8),
            expand=True,
        )

    def refresh(self) -> None:
        # Both the tile count and the drill-down come from list_by_category, so
        # a tile can never promise more entries than opening it shows —
        # categories_with_counts() counts archived-but-not-hidden rows too.
        names = [c for c, _ in items_service.categories_with_counts()]
        if self.query:
            needle = self.query.casefold()
            names = [c for c in names if needle in c.casefold()]
        rows = [(name, items_service.list_by_category(name)) for name in names]
        rows = [(name, items) for name, items in rows if items]
        if self.selected is not None and self.selected not in {c for c, _ in rows}:
            self.selected = None

        controls: list[ft.Control] = []
        if not rows:
            controls.append(theme.empty_state(t("list.empty")))
        else:
            controls.append(self._tiles(rows))
            if self.selected is not None:
                controls += self._detail(self.selected)
        self.body.controls = controls
        if self.body.page is not None:
            self.body.update()

    def on_search(self, query: str) -> None:
        self.query = query.strip()
        self.refresh()

    # --- tiles ------------------------------------------------------------

    def _tiles(self, rows: list[tuple[str, list[Item]]]) -> ft.Control:
        return ft.Row(
            [self._tile(category, items) for category, items in rows],
            wrap=True,
            spacing=theme.SPACE_4,
            run_spacing=theme.SPACE_4,
        )

    def _tile(self, category: str, items: list[Item]) -> ft.Control:
        per_type = {kind: len([i for i in items if i.type is kind]) for kind in TYPE_ORDER}
        chips = [
            theme.tag(
                t(TYPE_LABEL_PLURAL[kind], n=n),
                fill=theme.ACCENT_800 if self.selected == category else theme.NEUTRAL_800,
                color=theme.ACCENT_100 if self.selected == category else theme.NEUTRAL_200,
            )
            for kind, n in per_type.items()
            if n
        ]
        active = self.selected == category
        return ft.Container(
            ft.Column(
                [
                    ft.Row(
                        [
                            ft.Container(
                                ft.Text(
                                    category,
                                    style=ft.TextStyle(
                                        size=theme.SIZE_TITLE,
                                        font_family=theme.FONT_HEADING,
                                        color=theme.TEXT,
                                    ),
                                ),
                                expand=True,
                            ),
                            ft.Text(
                                str(len(items)),
                                style=ft.TextStyle(
                                    size=theme.SIZE_H4,
                                    font_family=theme.FONT_HEADING,
                                    color=theme.ACCENT if active else theme.TEXT_MUTED,
                                ),
                            ),
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                    ft.Row(chips, wrap=True, spacing=theme.SPACE_2, run_spacing=theme.SPACE_2),
                ],
                spacing=theme.SPACE_3,
                tight=True,
            ),
            width=TILE_WIDTH,
            bgcolor=theme.ACCENT_900 if active else theme.SURFACE,
            border=ft.border.all(1, theme.ACCENT_700 if active else theme.NEUTRAL_900),
            border_radius=theme.RADIUS_MD + 2,
            padding=theme.SPACE_4,
            on_click=lambda e, c=category: self._toggle(c),
            ink=False,
        )

    def _toggle(self, category: str) -> None:
        self.selected = None if self.selected == category else category
        self.refresh()

    # --- detail table -----------------------------------------------------

    def _detail(self, category: str) -> list[ft.Control]:
        items = items_service.list_by_category(category)
        head = ft.Row(
            [
                theme.heading(category, theme.SIZE_H5),
                theme.muted(t("categories.detail", n=len(items)), size=theme.SIZE_SMALL),
                theme.ghost_button(
                    t("categories.clear"), on_click=lambda e: self._toggle(category)
                ),
            ],
            spacing=theme.SPACE_3,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        if not items:
            return [head, theme.empty_state(t("list.empty"))]

        header = ft.Container(
            ft.Row(
                [
                    ft.Container(theme.kicker(t("categories.col.type"), theme.TEXT_MUTED), width=110),
                    ft.Container(
                        theme.kicker(t("categories.col.entry"), theme.TEXT_MUTED), expand=True
                    ),
                    ft.Container(
                        theme.kicker(t("categories.col.status"), theme.TEXT_MUTED), width=180
                    ),
                ],
                spacing=theme.SPACE_3,
            ),
            padding=ft.padding.only(theme.SPACE_4, theme.SPACE_3, theme.SPACE_4, theme.SPACE_3),
        )
        return [
            head,
            theme.card(
                ft.Column(
                    [header] + [self._detail_row(item) for item in items],
                    spacing=0,
                    tight=True,
                ),
                padding=0,
            ),
        ]

    def _detail_row(self, item: Item) -> ft.Control:
        return ft.Container(
            ft.Row(
                [
                    ft.Container(
                        theme.tag(t(f"item.type.{item.type.value}")), width=110
                    ),
                    ft.Container(
                        ft.Text(
                            item.title,
                            style=ft.TextStyle(size=theme.SIZE_SMALL, color=theme.TEXT),
                        ),
                        expand=True,
                    ),
                    ft.Container(
                        theme.muted(self._status(item), size=theme.SIZE_SMALL), width=180
                    ),
                ],
                spacing=theme.SPACE_3,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            padding=ft.padding.symmetric(theme.SPACE_2, theme.SPACE_4),
            on_click=lambda e, i=item.id: self._edit(i),
            ink=False,
        )

    def _status(self, item: Item) -> str:
        if item.done:
            return t("item.done")
        due = due_label(item.due_at, get_language())
        if due:
            return due
        if item.type is ItemType.NOTE:
            return t("wiki.updated", date=item.updated_at.strftime("%d.%m."))
        return t("categories.status.open")

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()
