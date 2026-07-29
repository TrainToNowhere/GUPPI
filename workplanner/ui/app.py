"""Main window: title bar, grouped sidebar, page header, view container.

The shell is built to the design mockups in `mockup/` — see ui/shell.py for the
three pieces it is made of. This module owns the wiring: which views exist,
which group they sit in, what the header shows for each, and the background
work that outlives a single view (the outbox worker and the reminder/briefing/
cleanup loop).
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
from workplanner.services import items as items_service
from workplanner.services import ollama_check
from workplanner.services import settings as settings_service
from workplanner.ui import shell, theme
from workplanner.ui.shell import Entry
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

# Which sidebar entries carry a live count. Chat, Today and the system group
# have nothing meaningful to count.
COUNTED = {
    "nav.appointments": ItemType.APPOINTMENT,
    "nav.tasks": ItemType.TASK,
    "nav.ideas": ItemType.IDEA,
    "nav.goals": ItemType.GOAL,
    "nav.wiki": ItemType.NOTE,
}


class App:
    def __init__(self, page: ft.Page):
        self.page = page
        self.client = default_client()
        self._briefing_attempts: tuple[date, int] | None = None
        self._cleanup_nudged: date | None = None
        self._worker_was_idle = False  # only announce a takeover after an idle phase
        page.title = t("app.title")
        page.window.width = 1440
        page.window.height = 900
        page.window.min_width = 1100
        page.window.min_height = 680
        # The title bar is ours, so the window reads as one surface.
        page.window.title_bar_hidden = True
        page.window.title_bar_buttons_hidden = True
        theme.apply(page)

        self.entries = [
            Entry("nav.chat", ft.Icons.CHAT_BUBBLE_OUTLINE, "", ChatView(page)),
            Entry("nav.today", ft.Icons.LIGHT_MODE_OUTLINED, "nav.group.plan",
                  TodayView(page, self.client)),
            Entry("nav.appointments", ft.Icons.CALENDAR_TODAY_OUTLINED, "nav.group.plan",
                  AppointmentsView(page)),
            Entry("nav.tasks", ft.Icons.CHECK_BOX_OUTLINED, "nav.group.plan",
                  ItemsListView(page, ItemType.TASK)),
            Entry("nav.ideas", ft.Icons.LIGHTBULB_OUTLINE, "nav.group.think",
                  ItemsListView(page, ItemType.IDEA)),
            Entry("nav.goals", ft.Icons.ADJUST, "nav.group.think",
                  ItemsListView(page, ItemType.GOAL)),
            Entry("nav.wiki", ft.Icons.MENU_BOOK_OUTLINED, "nav.group.think",
                  ItemsListView(page, ItemType.NOTE)),
            Entry("nav.categories", ft.Icons.SELL_OUTLINED, "nav.group.think",
                  CategoriesView(page)),
            Entry("nav.cleanup", ft.Icons.CLEANING_SERVICES_OUTLINED, "nav.group.system",
                  CleanupView(page, self.client)),
            Entry("nav.inference", ft.Icons.MONITOR_HEART_OUTLINED, "nav.group.system",
                  InferenceView(page)),
            Entry("nav.settings", ft.Icons.TUNE, "nav.group.system",
                  SettingsView(page, on_saved=self._on_settings_saved)),
        ]

        self.title_bar = shell.TitleBar(page, self._model_label())
        self.sidebar = shell.Sidebar(self.entries, on_select=self._show_view)
        self.header = shell.PageHeader(on_search=self._on_search)
        self.content = ft.Container(expand=True)
        self.banner_host = ft.Column([], tight=True, spacing=theme.SPACE_2)
        self.worker_banner = ft.Column([], tight=True, spacing=theme.SPACE_2)

        page.add(
            ft.Column(
                [
                    self.title_bar.control,
                    ft.Row(
                        [
                            self.sidebar.control,
                            theme.ground(
                                ft.Column(
                                    [
                                        self.banner_host,
                                        self.worker_banner,
                                        self.header.control,
                                        self.content,
                                    ],
                                    expand=True,
                                    spacing=0,
                                )
                            ),
                        ],
                        expand=True,
                        spacing=0,
                        vertical_alignment=ft.CrossAxisAlignment.STRETCH,
                    ),
                ],
                expand=True,
                spacing=0,
            )
        )
        self._show_view(1)  # Today
        self._check_ollama()
        recurrence.roll()
        page.run_task(self._run_worker)
        page.run_task(self._reminder_loop)

    # --- background work --------------------------------------------------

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
                theme.notice(t("worker.idle"), ft.Icons.PAUSE_CIRCLE_OUTLINE, tone="neutral")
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

    # --- navigation -------------------------------------------------------

    def _show_view(self, index: int) -> None:
        entry = self.entries[index]
        view = entry.view
        view.refresh()
        name = t(entry.key)
        self.title_bar.set_view(name)
        self.sidebar.select(index)
        self.sidebar.set_counts(self._counts())
        self.header.show(
            title=name,
            subtitle=getattr(view, "subtitle", "") or "",
            action=getattr(view, "primary_action", None),
            searchable=hasattr(view, "on_search"),
        )
        self.content.content = view.control
        self.page.update()

    def _counts(self) -> dict[str, int]:
        return {key: len(items_service.list_active(kind)) for key, kind in COUNTED.items()}

    def _refresh_current(self) -> None:
        self._show_view(self.sidebar.selected)

    def _on_search(self, query: str) -> None:
        view = self.entries[self.sidebar.selected].view
        handler = getattr(view, "on_search", None)
        if handler is not None:
            handler(query)

    def _on_settings_saved(self) -> None:
        self.title_bar.model_chip.content.controls[1].value = self._model_label()
        self._check_ollama()
        self._refresh_current()

    # --- ollama startup check ---------------------------------------------

    def _model_label(self) -> str:
        model = settings_service.get("model_standard") or settings_service.get("model_router")
        return t("shell.model.local", model=model) if model else t("shell.model.none")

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
                theme.notice(
                    message,
                    ft.Icons.WARNING_AMBER,
                    tone="warning",
                    action=(t("ollama.recheck"), lambda e: self._check_ollama()),
                )
            ]
        self.page.update()


def main(page: ft.Page) -> None:
    App(page)
