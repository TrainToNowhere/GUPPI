"""The application shell, built to the design mockups in `mockup/`.

Three pieces, all of them chrome rather than content:

* a custom title bar — brand, the current view as a breadcrumb, the active
  model, and the window buttons (the OS bar is hidden so the window reads as
  one surface);
* a sidebar grouped into PLANEN / DENKEN / SYSTEM, each entry carrying a live
  count, with Chat pulled out on top as the capture entry point (the mockup's
  profile chip is gone: the app is single-user and local, so there is no account
  for it to show);
* a page header — the view's title and subline on the left, search and the
  view's one primary action on the right.

Views declare what the header shows through the optional attributes
`subtitle`, `primary_action` and `on_search`; nothing here reaches into a view
beyond those.
"""

from __future__ import annotations

from typing import Callable, NamedTuple

import flet as ft

from workplanner.i18n import t
from workplanner.ui import theme

SIDEBAR_WIDTH = 248
TITLEBAR_HEIGHT = 44


class Entry(NamedTuple):
    """One sidebar destination."""

    key: str
    icon: str
    group: str  # the section label it sits under
    view: object


class PrimaryAction(NamedTuple):
    label: str
    icon: str
    on_click: Callable


def _group_label(value: str) -> ft.Container:
    return ft.Container(
        ft.Text(
            value.upper(),
            style=ft.TextStyle(
                size=theme.SIZE_KICKER,
                color=theme.TEXT_FAINT,
                letter_spacing=theme.SIZE_KICKER * 0.14,
            ),
        ),
        padding=ft.padding.only(theme.SPACE_4, theme.SPACE_6, theme.SPACE_4, theme.SPACE_2),
    )


class Sidebar:
    """The grouped destination list. Counts come from the caller each refresh,
    so the sidebar never queries the database itself."""

    def __init__(self, entries: list[Entry], on_select: Callable[[int], None]):
        self.entries = entries
        self.on_select = on_select
        self.selected = 0
        self._counts: dict[str, int] = {}
        self.body = ft.Column([], spacing=0, scroll=ft.ScrollMode.AUTO, expand=True)
        self.control = ft.Container(
            ft.Column(
                [self._chat_button(), self.body],
                spacing=0,
                expand=True,
            ),
            width=SIDEBAR_WIDTH,
            bgcolor=theme.CHROME,
            padding=ft.padding.only(0, theme.SPACE_3, 0, theme.SPACE_3),
        )
        self.rebuild()

    # --- the pieces that never change ------------------------------------

    def _chat_button(self) -> ft.Control:
        """Chat sits above the groups: it is how entries get in, not one of the
        places they end up."""
        index = next((i for i, e in enumerate(self.entries) if e.key == "nav.chat"), None)
        return ft.Container(
            ft.Row(
                [
                    ft.Icon(ft.Icons.CHAT_BUBBLE_OUTLINE, size=17, color=theme.TEXT),
                    ft.Text(
                        t("nav.chat"),
                        style=ft.TextStyle(size=theme.SIZE_BODY, font_family=theme.FONT_HEADING),
                        expand=True,
                    ),
                    ft.Text(
                        t("shell.capture").upper(),
                        style=ft.TextStyle(
                            size=theme.SIZE_KICKER,
                            color=theme.TEXT_MUTED,
                            letter_spacing=theme.SIZE_KICKER * 0.12,
                        ),
                    ),
                ],
                spacing=theme.SPACE_3,
            ),
            bgcolor=theme.SURFACE,
            border_radius=theme.RADIUS_MD,
            padding=ft.padding.symmetric(theme.SPACE_3, theme.SPACE_4),
            margin=ft.margin.symmetric(0, theme.SPACE_3),
            on_click=(lambda e: self.on_select(index)) if index is not None else None,
        )

    # --- destinations ------------------------------------------------------

    def set_counts(self, counts: dict[str, int]) -> None:
        self._counts = counts
        self.rebuild()

    def select(self, index: int) -> None:
        self.selected = index
        self.rebuild()

    def rebuild(self) -> None:
        controls: list[ft.Control] = []
        current_group: str | None = None
        for index, entry in enumerate(self.entries):
            if entry.group == "":  # chat, rendered above the groups
                continue
            if entry.group != current_group:
                current_group = entry.group
                controls.append(_group_label(t(entry.group)))
            controls.append(self._destination(index, entry))
        self.body.controls = controls
        if self.body.page is not None:
            self.body.update()

    def _destination(self, index: int, entry: Entry) -> ft.Control:
        active = index == self.selected
        ink = theme.TEXT if active else theme.TEXT_MUTED
        row: list[ft.Control] = [
            ft.Icon(entry.icon, size=17, color=theme.ACCENT if active else theme.NEUTRAL_600),
            ft.Text(
                t(entry.key),
                style=ft.TextStyle(
                    size=theme.SIZE_BODY,
                    color=ink,
                    font_family=theme.FONT_HEADING if active else None,
                ),
                expand=True,
            ),
        ]
        count = self._counts.get(entry.key)
        if count:
            row.append(theme.count_badge(count))
        return ft.Container(
            ft.Row(row, spacing=theme.SPACE_3),
            # The current entry: a solid accent bar on a lifted ground — the
            # accent as a line, exactly as the system's nav marks the current page.
            bgcolor=theme.NAV_ACTIVE if active else None,
            border=(
                ft.border.only(left=ft.BorderSide(2, theme.ACCENT_500))
                if active
                else ft.border.only(left=ft.BorderSide(2, ft.Colors.TRANSPARENT))
            ),
            border_radius=theme.RADIUS_MD,
            padding=ft.padding.symmetric(theme.SPACE_2, theme.SPACE_4),
            margin=ft.margin.symmetric(1, theme.SPACE_3),
            on_click=lambda e, i=index: self.on_select(i),
        )


class TitleBar:
    """Brand, breadcrumb, model chip and window buttons on one strip."""

    def __init__(self, page: ft.Page, model_label: str):
        self.page = page
        self.breadcrumb = ft.Text(
            "", style=ft.TextStyle(size=theme.SIZE_SMALL, color=theme.TEXT_MUTED)
        )
        self.model_chip = ft.Container(
            ft.Row(
                [
                    ft.Container(width=6, height=6, bgcolor=theme.ACCENT, border_radius=999),
                    ft.Text(
                        model_label,
                        style=ft.TextStyle(size=theme.SIZE_META, color=theme.NEUTRAL_300),
                    ),
                ],
                spacing=theme.SPACE_2,
                tight=True,
            ),
            bgcolor=theme.SURFACE,
            border_radius=999,
            padding=ft.padding.symmetric(theme.SPACE_1, theme.SPACE_3),
        )
        self.control = ft.Container(
            ft.Row(
                [
                    ft.WindowDragArea(
                        ft.Container(
                            ft.Row(
                                [
                                    ft.Icon(ft.Icons.AUTO_AWESOME, size=16, color=theme.ACCENT),
                                    ft.Text(
                                        t("app.brand"),
                                        style=ft.TextStyle(
                                            size=theme.SIZE_H5,
                                            font_family=theme.FONT_HEADING,
                                            color=theme.TEXT,
                                        ),
                                    ),
                                    self.breadcrumb,
                                ],
                                spacing=theme.SPACE_3,
                            ),
                            padding=ft.padding.only(theme.SPACE_4, 0, 0, 0),
                        ),
                        expand=True,
                        maximizable=True,
                    ),
                    self.model_chip,
                    self._window_buttons(),
                ],
                spacing=theme.SPACE_3,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            height=TITLEBAR_HEIGHT,
            bgcolor=theme.CHROME,
            padding=ft.padding.only(0, 0, theme.SPACE_3, 0),
        )

    def _window_buttons(self) -> ft.Control:
        def button(icon: str, on_click, fill: str | None = None) -> ft.Control:
            return ft.Container(
                ft.Icon(icon, size=14, color=theme.NEUTRAL_300),
                width=26,
                height=26,
                border_radius=999,
                bgcolor=fill or theme.SURFACE,
                alignment=ft.alignment.center,
                on_click=on_click,
            )

        return ft.Row(
            [
                button(ft.Icons.REMOVE, lambda e: self._minimize()),
                button(ft.Icons.CROP_SQUARE, lambda e: self._toggle_maximize()),
                button(ft.Icons.CLOSE, lambda e: self.page.window.close()),
            ],
            spacing=theme.SPACE_2,
            tight=True,
        )

    def _minimize(self) -> None:
        self.page.window.minimized = True
        self.page.update()

    def _toggle_maximize(self) -> None:
        self.page.window.maximized = not self.page.window.maximized
        self.page.update()

    def set_view(self, name: str) -> None:
        self.breadcrumb.value = f"— {name}"
        if self.breadcrumb.page is not None:
            self.breadcrumb.update()


class PageHeader:
    """Title and subline left, search and the view's primary action right."""

    def __init__(self, on_search: Callable[[str], None]):
        self.title = theme.heading("", theme.SIZE_H3)
        self.subtitle = theme.muted("")
        self.search = theme.text_field(
            hint_text=t("shell.search"),
            width=300,
            height=40,
            prefix_icon=ft.Icons.SEARCH,
            on_change=lambda e: on_search(e.control.value or ""),
        )
        self.action_host = ft.Row([], tight=True, spacing=theme.SPACE_2)
        self.control = ft.Container(
            ft.Row(
                [
                    ft.Column(
                        [self.title, self.subtitle],
                        tight=True,
                        spacing=theme.SPACE_1,
                        expand=True,
                    ),
                    self.search,
                    self.action_host,
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
                spacing=theme.SPACE_4,
            ),
            padding=ft.padding.only(
                theme.SPACE_8, theme.SPACE_6, theme.SPACE_8, theme.SPACE_6
            ),
        )

    def show(
        self,
        title: str,
        subtitle: str,
        action: PrimaryAction | None,
        searchable: bool,
    ) -> None:
        self.title.value = title
        self.subtitle.value = subtitle
        self.subtitle.visible = bool(subtitle)
        # The search box is part of the header everywhere; on a view that does
        # not filter it is simply disabled rather than missing, so the header
        # keeps its shape from view to view.
        self.search.disabled = not searchable
        self.search.value = ""
        self.action_host.controls = (
            [theme.primary_button(action.label, icon=action.icon, on_click=action.on_click)]
            if action
            else []
        )
