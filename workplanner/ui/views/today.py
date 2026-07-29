"""The Today dashboard, built to `mockup/` — a wide column beside a right rail.

Left: the morning briefing as a lit card, then the day plan as a timeline of
the day's appointments and due tasks. Right: what is coming up, what is due,
and a quick-capture box that drops straight into the outbox.
"""

from __future__ import annotations

import asyncio
from datetime import date

import flet as ft

from workplanner.db.models import CaptureMode, Item, ItemType
from workplanner.i18n import get_language, t
from workplanner.llm.client import LlmClient
from workplanner.services import assist
from workplanner.services import capture as capture_service
from workplanner.services import items as items_service
from workplanner.services import resurface
from workplanner.ui import theme
from workplanner.ui.item_dialog import ItemDialog
from workplanner.ui.shell import PrimaryAction

RAIL_WIDTH = 380

WEEKDAYS_LONG = {
    "de": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
    "en": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
}
MONTHS_LONG = {
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
           "August", "September", "Oktober", "November", "Dezember"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}


class TodayView:
    def __init__(self, page: ft.Page, client: LlmClient):
        self.page = page
        self.client = client
        self.day_plan: str | None = None
        self.plan_error: str | None = None
        self.plan_running = False
        self.briefing_running = False
        self.subtitle = ""
        self.primary_action = PrimaryAction(
            label=t("item.new"), icon=ft.Icons.ADD, on_click=lambda e: self.open_new_dialog()
        )
        self.quick_input = theme.text_field(
            hint_text=t("today.quick.hint"),
            prefix_icon=ft.Icons.MIC_NONE,
            on_submit=self._quick_capture,
        )
        self.main = ft.Column([], spacing=theme.SPACE_6, scroll=ft.ScrollMode.AUTO, expand=True)
        self.rail = ft.Column(
            [], spacing=theme.SPACE_4, scroll=ft.ScrollMode.AUTO, width=RAIL_WIDTH
        )
        self.control = ft.Container(
            ft.Row(
                [self.main, self.rail],
                spacing=theme.SPACE_6,
                vertical_alignment=ft.CrossAxisAlignment.START,
                expand=True,
            ),
            padding=ft.padding.only(theme.SPACE_8, 0, theme.SPACE_8, theme.SPACE_8),
            expand=True,
        )

    # --- assembly ---------------------------------------------------------

    def refresh(self) -> None:
        data = items_service.list_today()
        self.subtitle = self._subtitle(data)

        main: list[ft.Control] = []
        briefing = self._briefing_card()
        if briefing is not None:
            main.append(briefing)
        main.append(self._plan_section(data))
        main += self._resurface_section()
        self.main.controls = main

        self.rail.controls = [
            self._upcoming_card(data["appointments"]),
            self._due_card(data["tasks"]),
            self._quick_card(),
        ]
        if self.main.page is not None:
            self.main.update()
            self.rail.update()

    def _subtitle(self, data: dict) -> str:
        lang = get_language()
        today = date.today()
        weekday = WEEKDAYS_LONG.get(lang, WEEKDAYS_LONG["en"])[today.weekday()]
        month = MONTHS_LONG.get(lang, MONTHS_LONG["en"])[today.month - 1]
        return t(
            "today.subtitle",
            date=f"{weekday}, {today.day}. {month} {today.year}",
            appointments=len(data["appointments"]),
            tasks=len(data["tasks"]),
        )

    def open_new_dialog(self) -> None:
        ItemDialog(self.page, on_saved=self.refresh).open()

    # --- briefing ---------------------------------------------------------

    def _briefing_card(self) -> ft.Control | None:
        briefing = assist.latest_briefing()
        if briefing is None:
            return None
        text, created_at = briefing
        head = ft.Row(
            [
                ft.Container(
                    ft.Row(
                        [
                            theme.kicker(t("chat.kind.briefing")),
                            theme.muted(created_at.strftime("%H:%M"), size=theme.SIZE_META),
                        ],
                        spacing=theme.SPACE_3,
                    ),
                    expand=True,
                ),
                theme.ghost_button(
                    t("today.briefing.new"),
                    icon=ft.Icons.REFRESH,
                    disabled=self.briefing_running,
                    on_click=self._regenerate_briefing,
                ),
            ],
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        return ft.Container(
            ft.Column([head, theme.markdown(text)], spacing=theme.SPACE_3, tight=True),
            # The briefing is the one lit panel: a faint accent wash from the
            # left behind a solid accent edge — a line, not a flood.
            gradient=ft.LinearGradient(
                begin=ft.alignment.center_left,
                end=ft.alignment.center_right,
                colors=[theme.ACCENT_900, theme.SURFACE],
                stops=[0.0, 0.55],
            ),
            border=ft.border.only(
                left=ft.BorderSide(2, theme.ACCENT_500),
                top=ft.BorderSide(1, theme.NEUTRAL_900),
                right=ft.BorderSide(1, theme.NEUTRAL_900),
                bottom=ft.BorderSide(1, theme.NEUTRAL_900),
            ),
            border_radius=theme.RADIUS_MD + 2,
            padding=theme.SPACE_6,
        )

    def _regenerate_briefing(self, e: ft.ControlEvent) -> None:
        self.briefing_running = True
        self.refresh()
        self.page.run_task(self._run_briefing)

    async def _run_briefing(self) -> None:
        try:
            text = await asyncio.to_thread(assist.briefing_text, self.client)
            assist.store_briefing(text)
        except Exception as error:  # noqa: BLE001 — surfaced, must not crash the app
            self.plan_error = f"{type(error).__name__}: {error}"
        finally:
            self.briefing_running = False
        self.refresh()

    # --- day plan ---------------------------------------------------------

    def _plan_section(self, data: dict) -> ft.Control:
        rows: list[ft.Control] = [
            ft.Row(
                [
                    ft.Container(
                        ft.Row(
                            [
                                theme.heading(t("today.plan"), theme.SIZE_H5),
                                theme.muted(t("today.plan.subtitle"), size=theme.SIZE_SMALL),
                            ],
                            spacing=theme.SPACE_3,
                            vertical_alignment=ft.CrossAxisAlignment.CENTER,
                        ),
                        expand=True,
                    ),
                    theme.ghost_button(
                        t("today.plan.create"),
                        icon=ft.Icons.AUTO_AWESOME,
                        disabled=self.plan_running,
                        on_click=self._start_plan,
                    ),
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            )
        ]

        entries = sorted(
            [i for i in data["appointments"] + data["tasks"] if i.due_at is not None],
            key=lambda i: i.due_at,
        )
        if entries:
            rows.append(
                ft.Column([self._plan_row(item) for item in entries], spacing=1, tight=True)
            )
        elif not self.plan_running and not self.day_plan:
            rows.append(theme.empty_state(t("today.empty")))

        if self.plan_running:
            rows.append(
                ft.Row(
                    [
                        ft.ProgressRing(width=14, height=14, stroke_width=2, color=theme.ACCENT),
                        theme.muted(t("today.plan.running")),
                    ],
                    spacing=theme.SPACE_2,
                )
            )
        elif self.plan_error:
            rows.append(
                ft.Text(
                    t("today.plan.failed", error=self.plan_error),
                    color=theme.ERROR,
                    size=theme.SIZE_SMALL,
                )
            )
        elif self.day_plan:
            rows.append(theme.markdown(self.day_plan))
        return ft.Column(rows, spacing=theme.SPACE_3, tight=True)

    def _plan_row(self, item: Item) -> ft.Control:
        """One line of the day: time, an accent tick, the entry, its meta."""
        anchor = item.type is ItemType.APPOINTMENT
        return ft.Container(
            ft.Row(
                [
                    ft.Text(
                        item.due_at.strftime("%H:%M"),
                        width=64,
                        style=ft.TextStyle(
                            size=theme.SIZE_SMALL,
                            color=theme.TEXT if anchor else theme.TEXT_MUTED,
                        ),
                    ),
                    ft.Container(
                        width=2,
                        height=20,
                        bgcolor=theme.ACCENT_500 if anchor else theme.NEUTRAL_700,
                        border_radius=999,
                    ),
                    ft.Container(
                        ft.Text(
                            item.title,
                            style=ft.TextStyle(size=theme.SIZE_SMALL, color=theme.TEXT),
                        ),
                        expand=True,
                    ),
                    theme.muted(item.category or "", size=theme.SIZE_META),
                ],
                spacing=theme.SPACE_3,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            # Anchors of the day carry a tinted ground; everything else stays
            # on the page.
            bgcolor=theme.ACCENT_900 if anchor else None,
            border_radius=theme.RADIUS_SM + 2,
            padding=ft.padding.symmetric(theme.SPACE_3, theme.SPACE_3),
            on_click=lambda e, i=item.id: self._edit(i),
            ink=False,
        )

    def _start_plan(self, e: ft.ControlEvent) -> None:
        self.plan_running = True
        self.plan_error = None
        self.refresh()
        self.page.run_task(self._run_plan)

    async def _run_plan(self) -> None:
        try:
            # Local inference takes 30-90 s; never block the UI event loop.
            self.day_plan = await asyncio.to_thread(assist.day_plan_text, self.client)
        except Exception as error:  # noqa: BLE001 — surfaced in the card, must not crash the app
            self.day_plan = None
            self.plan_error = f"{type(error).__name__}: {error}"
        finally:
            self.plan_running = False
        self.refresh()

    # --- right rail -------------------------------------------------------

    def _rail_card(
        self, icon: str, title: str, trailing: str, body: list[ft.Control]
    ) -> ft.Control:
        head = ft.Row(
            [
                ft.Icon(icon, size=16, color=theme.NEUTRAL_500),
                ft.Container(
                    ft.Text(
                        title,
                        style=ft.TextStyle(
                            size=theme.SIZE_H5, font_family=theme.FONT_HEADING, color=theme.TEXT
                        ),
                    ),
                    expand=True,
                ),
                theme.muted(trailing, size=theme.SIZE_META),
            ],
            spacing=theme.SPACE_2,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )
        return theme.card(
            ft.Column([head] + body, spacing=theme.SPACE_3, tight=True), padding=theme.SPACE_4
        )

    def _upcoming_card(self, appointments: list[Item]) -> ft.Control:
        rows: list[ft.Control] = []
        for item in sorted(appointments, key=lambda i: (i.due_at is None, i.due_at)):
            rows.append(
                ft.Container(
                    ft.Row(
                        [
                            ft.Text(
                                item.due_at.strftime("%H:%M") if item.due_at else "–",
                                width=52,
                                style=ft.TextStyle(
                                    size=theme.SIZE_SMALL, color=theme.TEXT_MUTED
                                ),
                            ),
                            ft.Column(
                                [
                                    ft.Text(
                                        item.title,
                                        style=ft.TextStyle(
                                            size=theme.SIZE_SMALL, color=theme.TEXT
                                        ),
                                    )
                                ]
                                + (
                                    [theme.muted(item.category, size=theme.SIZE_META)]
                                    if item.category
                                    else []
                                ),
                                spacing=1,
                                tight=True,
                                expand=True,
                            ),
                        ],
                        spacing=theme.SPACE_3,
                    ),
                    on_click=lambda e, i=item.id: self._edit(i),
                    ink=False,
                    padding=ft.padding.symmetric(theme.SPACE_2, 0),
                )
            )
        if not rows:
            rows = [theme.muted(t("today.empty"), size=theme.SIZE_SMALL)]
        return self._rail_card(ft.Icons.CALENDAR_TODAY_OUTLINED, t("today.upcoming"), "", rows)

    def _due_card(self, tasks: list[Item]) -> ft.Control:
        rows: list[ft.Control] = []
        for item in tasks:
            rows.append(
                ft.Row(
                    [
                        ft.Checkbox(
                            value=item.done,
                            on_change=lambda e, i=item.id: self._set_done(i, e.control.value),
                        ),
                        ft.Column(
                            [
                                ft.Text(
                                    item.title,
                                    style=ft.TextStyle(size=theme.SIZE_SMALL, color=theme.TEXT),
                                )
                            ]
                            + (
                                [theme.muted(item.category, size=theme.SIZE_META)]
                                if item.category
                                else []
                            ),
                            spacing=1,
                            tight=True,
                            expand=True,
                        ),
                    ],
                    spacing=theme.SPACE_2,
                    vertical_alignment=ft.CrossAxisAlignment.CENTER,
                )
            )
        if not rows:
            rows = [theme.muted(t("today.empty"), size=theme.SIZE_SMALL)]
        open_count = len([i for i in tasks if not i.done])
        return self._rail_card(
            ft.Icons.CHECK_BOX_OUTLINED, t("today.due"), t("today.due.open", n=open_count), rows
        )

    def _quick_card(self) -> ft.Control:
        return self._rail_card(ft.Icons.BOLT_OUTLINED, t("today.quick"), "", [self.quick_input])

    def _quick_capture(self, e: ft.ControlEvent) -> None:
        text = (self.quick_input.value or "").strip()
        if not text:
            return
        capture_service.enqueue(text, CaptureMode.CAPTURE)
        self.quick_input.value = ""
        self.quick_input.update()
        self.page.open(ft.SnackBar(ft.Text(t("today.quick.queued"))))

    # --- resurfacing ------------------------------------------------------

    def _resurface_section(self) -> list[ft.Control]:
        items = resurface.due()
        if not items:
            return []
        controls: list[ft.Control] = [theme.section_title(t("resurface.title"))]
        for item in items:
            controls.append(
                theme.card(
                    ft.Column(
                        [
                            ft.Text(
                                item.title,
                                style=ft.TextStyle(
                                    size=theme.SIZE_TITLE, font_family=theme.FONT_HEADING
                                ),
                            ),
                            theme.muted(t("resurface.question"), size=theme.SIZE_META),
                            ft.Row(
                                [
                                    theme.ghost_button(
                                        t("resurface.done"),
                                        on_click=lambda e, i=item.id: self._resurface(
                                            resurface.mark_done, i
                                        ),
                                    ),
                                    theme.ghost_button(
                                        t("resurface.later"),
                                        on_click=lambda e, i=item.id: self._resurface(
                                            resurface.later, i
                                        ),
                                    ),
                                    theme.ghost_button(
                                        t("resurface.discard"),
                                        on_click=lambda e, i=item.id: self._resurface(
                                            resurface.discard, i
                                        ),
                                    ),
                                ],
                                alignment=ft.MainAxisAlignment.END,
                                spacing=theme.SPACE_1,
                            ),
                        ],
                        tight=True,
                        spacing=theme.SPACE_2,
                    )
                )
            )
        return controls

    def _resurface(self, action, item_id: int) -> None:
        action(item_id)
        self.refresh()

    # --- shared actions ---------------------------------------------------

    def _set_done(self, item_id: int, done: bool) -> None:
        items_service.set_done(item_id, done)
        self.refresh()

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()
