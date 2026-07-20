"""Today dashboard: today's appointments, due/overdue tasks, day plan."""

from __future__ import annotations

import asyncio

import flet as ft

from workplanner.db.models import Item
from workplanner.i18n import get_language, t
from workplanner.llm.client import LlmClient
from workplanner.services import assist
from workplanner.services import items as items_service
from workplanner.services import resurface
from workplanner.ui.format import due_label
from workplanner.ui.item_dialog import ItemDialog


class TodayView:
    def __init__(self, page: ft.Page, client: LlmClient):
        self.page = page
        self.client = client
        self.day_plan: str | None = None
        self.plan_error: str | None = None
        self.plan_running = False
        self.column = ft.Column(
            expand=True,
            spacing=10,
            scroll=ft.ScrollMode.AUTO,
            horizontal_alignment=ft.CrossAxisAlignment.START,
        )
        self.control = ft.Container(self.column, padding=10, expand=True)

    def refresh(self) -> None:
        data = items_service.list_today()
        controls: list[ft.Control] = self._briefing_section()
        if not data["appointments"] and not data["tasks"]:
            controls.append(ft.Container(ft.Text(t("today.empty"), italic=True), padding=20))
        if data["appointments"]:
            controls.append(ft.Text(t("today.appointments"), size=16, weight=ft.FontWeight.BOLD))
            controls += [self._row(i) for i in data["appointments"]]
        if data["tasks"]:
            controls.append(ft.Text(t("today.tasks"), size=16, weight=ft.FontWeight.BOLD))
            controls += [self._row(i) for i in data["tasks"]]
        controls.append(self._plan_section())
        controls += self._resurface_section()
        self.column.controls = controls
        if self.column.page is not None:
            self.column.update()

    def open_new_dialog(self) -> None:
        ItemDialog(self.page, on_saved=self.refresh).open()

    # --- morning briefing -------------------------------------------------

    def _briefing_section(self) -> list[ft.Control]:
        briefing = assist.latest_briefing()
        if briefing is None:
            return []
        text, _created_at = briefing
        return [
            ft.Card(
                ft.Container(
                    ft.Column(
                        [
                            ft.Text(t("chat.kind.briefing"), size=16, weight=ft.FontWeight.BOLD),
                            ft.Markdown(text, selectable=True),
                        ],
                        tight=True,
                        spacing=8,
                    ),
                    padding=12,
                )
            )
        ]

    def _row(self, item: Item) -> ft.Control:
        subtitle = " · ".join(p for p in (due_label(item.due_at, get_language()), item.category) if p)
        return ft.Card(
            ft.ListTile(
                title=ft.Text(item.title, weight=ft.FontWeight.W_500),
                subtitle=ft.Text(subtitle) if subtitle else None,
                on_click=lambda e, item_id=item.id: self._edit(item_id),
            )
        )

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()

    # --- resurfacing ------------------------------------------------------

    def _resurface_section(self) -> list[ft.Control]:
        items = resurface.due()
        if not items:
            return []
        controls: list[ft.Control] = [ft.Text(t("resurface.title"), size=16, weight=ft.FontWeight.BOLD)]
        for item in items:
            controls.append(
                ft.Card(
                    ft.Container(
                        ft.Column(
                            [
                                ft.Text(item.title, weight=ft.FontWeight.W_500),
                                ft.Text(t("resurface.question"), size=12, italic=True),
                                ft.Row(
                                    [
                                        ft.TextButton(
                                            t("resurface.done"),
                                            on_click=lambda e, i=item.id: self._resurface(resurface.mark_done, i),
                                        ),
                                        ft.TextButton(
                                            t("resurface.later"),
                                            on_click=lambda e, i=item.id: self._resurface(resurface.later, i),
                                        ),
                                        ft.TextButton(
                                            t("resurface.discard"),
                                            on_click=lambda e, i=item.id: self._resurface(resurface.discard, i),
                                        ),
                                    ],
                                    alignment=ft.MainAxisAlignment.END,
                                ),
                            ],
                            tight=True,
                            spacing=4,
                        ),
                        padding=12,
                    )
                )
            )
        return controls

    def _resurface(self, action, item_id: int) -> None:
        action(item_id)
        self.refresh()

    # --- day plan ---------------------------------------------------------

    def _plan_section(self) -> ft.Control:
        body: list[ft.Control] = [
            ft.Row(
                [
                    ft.Text(t("today.plan"), size=16, weight=ft.FontWeight.BOLD, expand=True),
                    ft.OutlinedButton(
                        t("today.plan.create"),
                        icon=ft.Icons.AUTO_AWESOME,
                        disabled=self.plan_running,
                        on_click=self._start_plan,
                    ),
                ]
            )
        ]
        if self.plan_running:
            body.append(
                ft.Row([ft.ProgressRing(width=14, height=14, stroke_width=2), ft.Text(t("today.plan.running"))])
            )
        elif self.plan_error:
            body.append(ft.Text(t("today.plan.failed", error=self.plan_error), color=ft.Colors.ERROR))
        elif self.day_plan:
            body.append(ft.Markdown(self.day_plan, selectable=True))
        return ft.Card(ft.Container(ft.Column(body, tight=True, spacing=8), padding=12))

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
