"""One view for every item type, built to the mockups in `mockup/`.

Two shapes, not four:

* tasks, ideas and goals — the same list, down to the filter chips, the
  checkbox and the actions. They are separate tabs because a goal is not a
  task, not because they behave differently; anything that made one of them
  special (ideas had no filters and a checkbox that archived) was a bug, not a
  feature. Ideas keep exactly one thing of their own: the action that turns a
  raw idea into a task ("rohes bleibt roh, bis du es umwandelst").
* notes — a tile grid, since a note is a page rather than a line.

Each of the four filter chips carries its own count, so the shape of a list is
readable without clicking through it.

Every tile opens in place: clicking it unfolds its notes and its actions
instead of jumping into a dialog. Editing is deliberately behind its own
button, so opening an entry to read it never puts it in an editor.
"""

from __future__ import annotations

from datetime import date, datetime

import flet as ft

from workplanner.db.models import Item, ItemType, Priority
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.ui import theme
from workplanner.ui.format import due_label
from workplanner.ui.item_dialog import ItemDialog
from workplanner.ui.shell import PrimaryAction

# Nocturne carries a single chroma, so priority reads off the tonal ramp: the
# accent is spent on what actually needs attention, the rest stay neutral.
PRIORITY_COLORS = {
    Priority.HIGH: theme.ACCENT,
    Priority.MEDIUM: theme.TEXT_MUTED,
    Priority.LOW: theme.TEXT_FAINT,
}

SUBTITLE_KEY = {
    ItemType.TASK: "tasks.subtitle",
    ItemType.IDEA: "ideas.subtitle",
    ItemType.GOAL: "goals.subtitle",
    ItemType.NOTE: "wiki.subtitle",
}

NEW_LABEL = {
    ItemType.TASK: "tasks.new",
    ItemType.IDEA: "ideas.new",
    ItemType.GOAL: "goals.new",
    ItemType.NOTE: "wiki.new",
}

TILE_WIDTH = 340

# Rows stop well short of the right edge: content hugs the left and leaves the
# right to air, the way the mockups (and Nocturne) lay a page out. Tiles are
# exempt — a grid wants the full width.
LIST_WIDTH = 960


class ItemsListView:
    def __init__(self, page: ft.Page, item_type: ItemType):
        self.page = page
        self.item_type = item_type
        self.subtitle = t(SUBTITLE_KEY[item_type])
        self.primary_action = PrimaryAction(
            label=t(NEW_LABEL[item_type]),
            icon=ft.Icons.ADD,
            on_click=lambda e: self.open_new_dialog(),
        )
        self.filter = "open"  # open | today | done | all — tasks and goals only
        self.query = ""
        self.expanded: set[int] = set()  # tiles currently unfolded
        self.body = ft.Column(
            [],
            spacing=theme.SPACE_2,
            scroll=ft.ScrollMode.AUTO,
            expand=True,
            width=None if item_type is ItemType.NOTE else LIST_WIDTH,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )
        self.control = ft.Container(
            self.body,
            padding=ft.padding.only(theme.SPACE_8, 0, theme.SPACE_8, theme.SPACE_8),
            expand=True,
        )

    # --- data -------------------------------------------------------------

    def _items(self) -> list[Item]:
        items = self._filtered(items_service.list_active(self.item_type), self.filter)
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

    @staticmethod
    def _filtered(items: list[Item], key: str) -> list[Item]:
        """One filter rule for every list, so the four chips mean the same
        thing in Aufgaben, Ideen and Ziele."""
        if key == "open":
            return [i for i in items if not i.done]
        if key == "done":
            return [i for i in items if i.done]
        if key == "today":
            today = date.today()
            return [i for i in items if i.due_at and i.due_at.date() <= today]
        return items

    def refresh(self) -> None:
        items = self._items()
        controls: list[ft.Control] = []
        if self.item_type is not ItemType.NOTE:
            controls.append(self._filters())
        if not items:
            controls.append(theme.empty_state(t("list.empty")))
        elif self.item_type is ItemType.NOTE:
            controls.append(self._tiles(items))
        else:
            controls += [self._row(item) for item in items]
        self.body.controls = controls
        if self.body.page is not None:
            self.body.update()

    def on_search(self, query: str) -> None:
        self.query = query.strip()
        self.refresh()

    def open_new_dialog(self) -> None:
        ItemDialog(self.page, on_saved=self.refresh, default_type=self.item_type).open()

    # --- filters ----------------------------------------------------------

    def _filters(self) -> ft.Control:
        # Every chip carries its count, not just the first one: "Erledigt" with
        # no number next to "Offen (5)" reads as a different kind of thing.
        # Counted before the search, so the chips stay the shape of the list
        # rather than of the query.
        all_items = items_service.list_active(self.item_type)
        options = [
            (key, t(f"tasks.filter.{key}", n=len(self._filtered(all_items, key))))
            for key in ("open", "today", "done", "all")
        ]
        return ft.Container(
            ft.Row(
                [
                    theme.chip(
                        label,
                        active=self.filter == key,
                        on_click=lambda e, k=key: self._set_filter(k),
                    )
                    for key, label in options
                ],
                spacing=theme.SPACE_2,
            ),
            padding=ft.padding.only(bottom=theme.SPACE_4),
        )

    def _set_filter(self, key: str) -> None:
        self.filter = key
        self.refresh()

    # --- rows -------------------------------------------------------------

    def _row(self, item: Item) -> ft.Control:
        """A task/goal/idea tile: the line itself, and — once unfolded — its
        notes and its actions. The tile never opens the editor; `Bearbeiten`
        does, exactly as in the wiki grid."""
        open_ = item.id in self.expanded
        lang = get_language()
        meta = [p for p in (due_label(item.due_at, lang),) if p]
        if item.tags:
            meta.append(" ".join(f"#{tag}" for tag in item.tags))

        # The same checkbox in all three lists: it ticks the entry off. It used
        # to archive an idea instead — the same control silently doing
        # something irreversible in one tab out of three.
        left: list[ft.Control] = [
            ft.Checkbox(
                value=item.done,
                on_change=lambda e, i=item.id: self._toggle_done(i, e.control.value),
            )
        ]

        title = ft.Text(
            item.title,
            style=ft.TextStyle(
                size=theme.SIZE_H5,
                color=theme.TEXT_MUTED if item.done else theme.TEXT,
                decoration=ft.TextDecoration.LINE_THROUGH if item.done else None,
            ),
        )
        body = ft.Column(
            [title] + ([theme.muted(" · ".join(meta), size=theme.SIZE_SMALL)] if meta else []),
            spacing=2,
            tight=True,
            expand=True,
        )

        trailing: list[ft.Control] = []
        if item.category:
            trailing.append(theme.tag(item.category, fill=theme.NEUTRAL_800, color=theme.NEUTRAL_200))
        if item.priority is not None and item.type is not ItemType.IDEA:
            trailing.append(
                ft.Text(
                    t(f"item.priority.{item.priority.value}"),
                    style=ft.TextStyle(
                        size=theme.SIZE_SMALL, color=PRIORITY_COLORS[item.priority]
                    ),
                )
            )
        trailing.append(
            ft.Icon(
                ft.Icons.KEYBOARD_ARROW_UP if open_ else ft.Icons.KEYBOARD_ARROW_DOWN,
                size=16,
                color=theme.ACCENT if open_ else theme.NEUTRAL_600,
            )
        )

        rows: list[ft.Control] = [
            ft.Row(
                left + [body] + trailing,
                spacing=theme.SPACE_3,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        ]
        if open_:
            rows.append(self._details(item))
        return ft.Container(
            ft.Column(rows, spacing=theme.SPACE_3, tight=True),
            bgcolor=theme.SURFACE,
            border=ft.border.all(1, theme.ACCENT_800 if open_ else theme.NEUTRAL_900),
            border_radius=theme.RADIUS_MD + 2,
            padding=ft.padding.symmetric(theme.SPACE_4, theme.SPACE_4),
            on_click=lambda e, i=item.id: self._toggle_tile(i),
            ink=False,
        )

    def _details(self, item: Item) -> ft.Control:
        """The unfolded half of a row: the entry's notes over its actions."""
        actions: list[ft.Control] = [
            theme.ghost_button(
                t("action.edit"),
                icon=ft.Icons.EDIT_OUTLINED,
                on_click=lambda e, i=item.id: self._edit(i),
            )
        ]
        if item.type is ItemType.IDEA:
            actions.append(
                theme.ghost_button(
                    f"→ {t('ideas.to_task')}",
                    on_click=lambda e, i=item.id: self._convert(i),
                )
            )
        actions.append(
            theme.ghost_button(
                t("item.archive"),
                icon=ft.Icons.ARCHIVE_OUTLINED,
                on_click=lambda e, i=item.id: self._archive(i),
            )
        )
        return ft.Column(
            [
                theme.body(item.notes) if item.notes else theme.muted(t("item.no_notes")),
                ft.Row(actions, alignment=ft.MainAxisAlignment.END, spacing=theme.SPACE_1),
            ],
            spacing=theme.SPACE_2,
            tight=True,
        )

    # --- tiles (notes) ----------------------------------------------------

    def _tiles(self, items: list[Item]) -> ft.Control:
        return ft.Row(
            [self._tile(item) for item in items],
            wrap=True,
            spacing=theme.SPACE_4,
            run_spacing=theme.SPACE_4,
        )

    def _tile(self, item: Item) -> ft.Control:
        open_ = item.id in self.expanded
        rows: list[ft.Control] = [
            ft.Row(
                [
                    ft.Container(
                        theme.kicker(item.category or t("item.type.NOTE")), expand=True
                    ),
                    ft.Icon(
                        ft.Icons.KEYBOARD_ARROW_UP if open_ else ft.Icons.KEYBOARD_ARROW_DOWN,
                        size=16,
                        color=theme.ACCENT if open_ else theme.NEUTRAL_600,
                    ),
                ]
            ),
            ft.Text(item.title, style=ft.TextStyle(size=theme.SIZE_H5, color=theme.TEXT)),
            theme.muted(
                t("wiki.updated", date=_short_date(item.updated_at)), size=theme.SIZE_SMALL
            ),
        ]
        if open_:
            rows.append(
                theme.body(item.notes) if item.notes else theme.muted(t("wiki.empty_note"))
            )
            rows.append(
                ft.Row(
                    [
                        theme.ghost_button(
                            t("action.edit"),
                            icon=ft.Icons.EDIT_OUTLINED,
                            on_click=lambda e, i=item.id: self._edit(i),
                        ),
                        theme.ghost_button(
                            t("item.archive"),
                            icon=ft.Icons.ARCHIVE_OUTLINED,
                            on_click=lambda e, i=item.id: self._archive(i),
                        ),
                    ],
                    alignment=ft.MainAxisAlignment.END,
                    spacing=theme.SPACE_1,
                )
            )
        return ft.Container(
            ft.Column(rows, spacing=theme.SPACE_2, tight=True),
            width=TILE_WIDTH,
            bgcolor=theme.SURFACE,
            border=ft.border.all(1, theme.ACCENT_800 if open_ else theme.NEUTRAL_900),
            border_radius=theme.RADIUS_MD + 2,
            padding=theme.SPACE_4,
            # Clicking the tile opens the note; editing has its own button, so
            # reading a note never lands in a dialog.
            on_click=lambda e, i=item.id: self._toggle_tile(i),
            ink=False,
        )

    def _toggle_tile(self, item_id: int) -> None:
        self.expanded.symmetric_difference_update({item_id})
        self.refresh()

    # --- actions ----------------------------------------------------------

    def _toggle_done(self, item_id: int, done: bool) -> None:
        items_service.set_done(item_id, done)
        self.refresh()

    def _archive(self, item_id: int) -> None:
        items_service.archive(item_id)
        self.refresh()
        self.page.open(ft.SnackBar(ft.Text(t("item.archived"))))

    def _convert(self, item_id: int) -> None:
        """An idea becomes a task in place — the entry keeps its history."""
        items_service.update(item_id, type=ItemType.TASK)
        self.refresh()
        self.page.open(ft.SnackBar(ft.Text(t("ideas.converted"))))

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()


def _short_date(value: datetime | None) -> str:
    return value.strftime("%d.%m.") if value else "–"
