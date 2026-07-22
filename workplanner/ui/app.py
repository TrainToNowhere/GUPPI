"""Main window: navigation rail, view container, Ollama status banner, FAB.

Also owns the background work that outlives a single view: the outbox worker
and the reminder/briefing/cleanup loop.
"""

from __future__ import annotations

import flet as ft

import asyncio
import logging
from datetime import date

from workplanner import worker
from workplanner.db.models import ItemType
from workplanner.llm.client import default_client
from workplanner.services import assist, cleanup, recurrence, reminders
from workplanner.i18n import t
from workplanner.services import ollama_check
from workplanner.services import settings as settings_service
from workplanner.ui.views.categories import CategoriesView
from workplanner.ui.views.chat import ChatView
from workplanner.ui.views.cleanup import CleanupView
from workplanner.ui.views.appointments import AppointmentsView
from workplanner.ui.views.inference_view import InferenceView
from workplanner.ui.views.items_list import ItemsListView
from workplanner.ui.views.settings_view import SettingsView
from workplanner.ui.views.today import TodayView

# A briefing that keeps failing (Ollama down at start of day) is retried a few
# times, then dropped for the day rather than retried every minute.
BRIEFING_MAX_ATTEMPTS = 3


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        self.client = default_client()
        self._briefing_attempts: tuple[date, int] | None = None
        self._cleanup_nudged: date | None = None
        self._worker_was_idle = False  # only announce a takeover after an idle phase
        page.title = t("app.title")
        page.window.width = 1100
        page.window.height = 760

        self.views = [
            ("nav.today", ft.Icons.TODAY, TodayView(page, self.client)),
            ("nav.chat", ft.Icons.CHAT_OUTLINED, ChatView(page)),
            ("nav.tasks", ft.Icons.CHECK_CIRCLE_OUTLINE, ItemsListView(page, ItemType.TASK)),
            ("nav.appointments", ft.Icons.CALENDAR_MONTH, AppointmentsView(page)),
            ("nav.ideas", ft.Icons.LIGHTBULB_OUTLINE, ItemsListView(page, ItemType.IDEA)),
            ("nav.goals", ft.Icons.FLAG_OUTLINED, ItemsListView(page, ItemType.GOAL)),
            ("nav.wiki", ft.Icons.MENU_BOOK_OUTLINED, ItemsListView(page, ItemType.NOTE)),
            ("nav.categories", ft.Icons.FOLDER_OUTLINED, CategoriesView(page)),
            ("nav.cleanup", ft.Icons.CLEANING_SERVICES_OUTLINED, CleanupView(page, self.client)),
            ("nav.inference", ft.Icons.SPEED_OUTLINED, InferenceView(page)),
            ("nav.settings", ft.Icons.SETTINGS_OUTLINED, SettingsView(page, on_saved=self._on_settings_saved)),
        ]

        self.rail = ft.NavigationRail(
            selected_index=0,
            label_type=ft.NavigationRailLabelType.ALL,
            min_width=90,
            destinations=[
                ft.NavigationRailDestination(icon=icon, label=t(key)) for key, icon, _ in self.views
            ],
            on_change=self._nav_change,
        )
        self.content = ft.Container(expand=True)
        self.banner_host = ft.Column([], tight=True)
        self.worker_banner = ft.Column([], tight=True)
        self.fab = ft.FloatingActionButton(icon=ft.Icons.ADD, tooltip=t("item.new"), on_click=self._fab_click)
        page.floating_action_button = self.fab

        page.add(
            ft.Column(
                [
                    self.banner_host,
                    self.worker_banner,
                    ft.Row(
                        [self.rail, ft.VerticalDivider(width=1), self.content],
                        expand=True,
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                ],
                expand=True,
            )
        )
        self._show_view(0)
        self._check_ollama()
        recurrence.roll()
        page.run_task(self._run_worker)
        page.run_task(self._reminder_loop)

    async def _run_worker(self) -> None:
        await worker.run(self.client, self._on_capture_processed, on_active=self._on_worker_active)

    async def _on_capture_processed(self) -> None:
        """Called by the worker after each capture; refreshes the visible view."""
        self._refresh_current()

    async def _on_worker_active(self, active: bool) -> None:
        """Another instance holds the outbox lock — say so rather than letting
        captures pile up with no explanation."""
        if active:
            if self._worker_was_idle:
                self.page.open(ft.SnackBar(ft.Text(t("worker.took_over"))))
            self.worker_banner.controls = []
        else:
            self._worker_was_idle = True
            self.worker_banner.controls = [
                ft.Container(
                    ft.Row([ft.Icon(ft.Icons.PAUSE_CIRCLE_OUTLINE), ft.Text(t("worker.idle"), expand=True)]),
                    bgcolor=ft.Colors.SURFACE_CONTAINER_HIGHEST,
                    padding=10,
                )
            ]
        self.page.update()

    async def _reminder_loop(self) -> None:
        """Fire due reminders every 60 s; roll recurring items and brief once a day."""
        last_roll = None
        while True:
            try:
                fired = await reminders.fire_due()
                if last_roll != date.today():
                    recurrence.roll()
                    last_roll = date.today()
                if fired:
                    self._refresh_current()
                await self._maybe_brief()
                await self._maybe_nudge_cleanup()
            except Exception:  # noqa: BLE001 — background loop must survive
                logging.getLogger(__name__).exception("reminder loop iteration failed")
            await asyncio.sleep(60)

    async def _maybe_brief(self) -> None:
        """Generate and notify today's morning briefing once, from its time on."""
        if not assist.briefing_is_due():
            return
        today = date.today()
        day, attempts = self._briefing_attempts or (today, 0)
        attempts = attempts if day == today else 0
        if attempts >= BRIEFING_MAX_ATTEMPTS:
            return
        self._briefing_attempts = (today, attempts + 1)

        text = await asyncio.to_thread(assist.briefing_text, self.client)
        await reminders.notify(t("chat.kind.briefing"), text)
        assist.store_briefing(text)
        self._refresh_current()

    async def _maybe_nudge_cleanup(self) -> None:
        """Remind once a day that the weekly cleanup is due; never run it unasked."""
        today = date.today()
        if self._cleanup_nudged == today or not cleanup.is_due():
            return
        self._cleanup_nudged = today
        await reminders.notify(t("nav.cleanup"), t("cleanup.due"))

    # --- navigation -----------------------------------------------------

    def _nav_change(self, e: ft.ControlEvent) -> None:
        self._show_view(e.control.selected_index)

    def _show_view(self, index: int) -> None:
        view = self.views[index][2]
        view.refresh()
        self.content.content = view.control
        self.fab.visible = hasattr(view, "open_new_dialog")
        self.page.update()

    def _refresh_current(self) -> None:
        self._show_view(self.rail.selected_index or 0)

    def _on_settings_saved(self) -> None:
        self._check_ollama()
        self._refresh_current()

    def _fab_click(self, e: ft.ControlEvent) -> None:
        view = self.views[self.rail.selected_index or 0][2]
        if hasattr(view, "open_new_dialog"):
            view.open_new_dialog()

    # --- ollama startup check -------------------------------------------

    def _check_ollama(self) -> None:
        base_url = settings_service.get("ollama_base_url") or "http://localhost:11434"
        configured = (
            settings_service.get("model_router"),
            settings_service.get("model_standard"),
            settings_service.get("model_quality"),
        )
        models = list(dict.fromkeys(m for m in configured if m))  # unique, order kept
        status = ollama_check.check(base_url, models)

        if status.ok:
            self.banner_host.controls = []
        else:
            if not status.reachable:
                message = t("ollama.unreachable", url=base_url)
            else:
                message = t(
                    "ollama.missing_models",
                    models=", ".join(status.missing_models),
                    commands="; ".join(f"ollama pull {m}" for m in status.missing_models),
                )
            self.banner_host.controls = [
                ft.Container(
                    ft.Row(
                        [
                            ft.Icon(ft.Icons.WARNING_AMBER, color=ft.Colors.AMBER),
                            ft.Text(message, expand=True),
                            ft.TextButton(t("ollama.recheck"), on_click=lambda e: self._check_ollama()),
                        ]
                    ),
                    bgcolor=ft.Colors.BROWN,
                    padding=10,
                )
            ]
        self.page.update()


def main(page: ft.Page) -> None:
    App(page)
