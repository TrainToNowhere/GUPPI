"""TUI shell: sidebar navigation, view container, Ollama banner.

Owns the background work that outlives a single view — the outbox worker and
the reminder/briefing/cleanup loop — exactly as ui/app.py does for the GUI.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, ListItem, ListView, Static

from workplanner import worker
from workplanner.db.models import ItemType
from workplanner.i18n import t
from workplanner.llm.client import default_client
from workplanner.services import assist, cleanup, ollama_check, recurrence, reminders
from workplanner.services import settings as settings_service
from workplanner.tui.screens.item_dialog import ItemDialog
from workplanner.tui.views.appointments import AppointmentsView
from workplanner.tui.views.categories import CategoriesView
from workplanner.tui.views.chat import ChatView
from workplanner.tui.views.cleanup import CleanupView
from workplanner.tui.views.inference_view import InferenceView
from workplanner.tui.views.items_list import ItemsListView
from workplanner.tui.views.settings_view import SettingsView
from workplanner.tui.views.today import TodayView

log = logging.getLogger(__name__)

# Same policy as the GUI: a briefing that keeps failing (Ollama down at the
# start of the day) is retried a few times, then dropped for the day.
BRIEFING_MAX_ATTEMPTS = 3

REMINDER_INTERVAL_SECONDS = 60


class WorkPlannerApp(App):
    CSS_PATH = "app.tcss"
    TITLE = t("app.title")

    BINDINGS = [
        ("ctrl+q", "quit", t("action.quit")),
        ("escape", "focus_nav", t("action.sidebar")),
        ("ctrl+n", "new_item", t("item.new")),
        ("ctrl+b", "toggle_sidebar", t("action.sidebar.toggle")),
        ("f5", "recheck_ollama", t("ollama.recheck")),
    ]

    def __init__(self, run_worker_loop: bool = True) -> None:
        super().__init__()
        self.client = default_client()
        self.run_worker_loop = run_worker_loop
        self._briefing_attempts: tuple[date, int] | None = None
        self._cleanup_nudged: date | None = None
        self._last_roll: date | None = None
        self._worker_active: bool | None = None
        self._worker_was_idle = False  # only announce a takeover after an idle phase
        # (nav key, widget id) in sidebar order — the single source of truth for
        # navigation, so adding a view means adding one line here and in _views().
        self.nav = [
            ("nav.today", "today"),
            ("nav.chat", "chat"),
            ("nav.tasks", "tasks"),
            ("nav.appointments", "appointments-view"),
            ("nav.ideas", "ideas"),
            ("nav.goals", "goals"),
            ("nav.wiki", "wiki"),
            ("nav.categories", "categories-view"),
            ("nav.cleanup", "cleanup-view"),
            ("nav.inference", "inference-view"),
            ("nav.settings", "settings-view"),
        ]

    def _views(self) -> list:
        return [
            TodayView(self.client),
            ChatView(),
            ItemsListView(ItemType.TASK, "tasks"),
            AppointmentsView(),
            ItemsListView(ItemType.IDEA, "ideas"),
            ItemsListView(ItemType.GOAL, "goals"),
            ItemsListView(ItemType.NOTE, "wiki"),
            CategoriesView(),
            CleanupView(self.client),
            InferenceView(),
            SettingsView(on_saved=self._on_settings_saved),
        ]

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("", id="banner", classes="hidden")
        yield Static("", id="worker-banner", classes="hidden")
        with Horizontal(id="body"):
            yield ListView(
                *[ListItem(Static(t(key)), id=key.replace(".", "-")) for key, _ in self.nav],
                id="nav",
            )
            with Vertical(id="content"):
                yield from self._views()
        yield Footer()

    def on_mount(self) -> None:
        self._show(0)
        self.query_one("#nav", ListView).index = 0
        self._check_ollama()
        recurrence.roll()
        if self.run_worker_loop:
            self.run_worker(
                worker.run(self.client, self._on_capture_processed, on_active=self._on_worker_active),
                name="outbox",
            )
        else:
            self.notify(t("tui.worker.disabled"), severity="warning")
        # A timer rather than a `while True` worker: Textual stops it on unmount,
        # so shutdown never waits out a pending sleep.
        self.set_interval(REMINDER_INTERVAL_SECONDS, self._reminder_tick)

    # --- navigation --------------------------------------------------------

    def _active_view(self):
        for _key, widget_id in self.nav:
            widget = self.query_one(f"#{widget_id}")
            if not widget.has_class("hidden"):
                return widget
        return None

    def _show(self, index: int) -> None:
        nav_key, active_id = self.nav[index]
        for _key, widget_id in self.nav:
            self.query_one(f"#{widget_id}").set_class(widget_id != active_id, "hidden")
        self.sub_title = t(nav_key)
        self.run_worker(self._refresh_current(), exclusive=True, group="refresh")

    def _enter_view(self, index: int) -> None:
        """Move focus into the view, so its bindings reach the footer."""
        view = self.query_one(f"#{self.nav[index][1]}")
        if hasattr(view, "focus_input"):
            view.focus_input()
        elif hasattr(view, "focus_list"):
            view.focus_list()
        else:
            view.focus()

    def on_list_view_highlighted(self, event: ListView.Highlighted) -> None:
        # Arrowing through the sidebar switches the view but keeps focus there;
        # stealing it on every keypress would make the sidebar unusable.
        if event.list_view.id == "nav" and event.item is not None:
            self._show(event.list_view.index or 0)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "nav":
            self._enter_view(event.list_view.index or 0)

    def action_new_item(self) -> None:
        """The GUI's floating action button: create an entry from anywhere.

        The type follows the active view, so Ctrl+N in "Ideen" makes an idea.
        """
        view = self._active_view()
        item_type = getattr(view, "item_type", None)
        if isinstance(view, AppointmentsView):
            item_type = ItemType.APPOINTMENT
        self.push_screen(
            ItemDialog(default_type=item_type or ItemType.TASK),
            lambda saved: self.run_worker(self._refresh_current()),
        )

    def action_focus_nav(self) -> None:
        self.query_one("#nav", ListView).focus()

    async def _refresh_current(self) -> None:
        view = self._active_view()
        if view is not None and hasattr(view, "refresh_view"):
            await view.refresh_view()

    def action_toggle_sidebar(self) -> None:
        self.query_one("#nav").toggle_class("hidden")

    def _on_settings_saved(self) -> None:
        self._check_ollama()

    # --- background work ---------------------------------------------------

    async def _on_capture_processed(self) -> None:
        """Called by the outbox worker after each capture; refreshes the visible view."""
        await self._refresh_current()

    async def _on_worker_active(self, active: bool) -> None:
        """The outbox lock changed hands — say so instead of silently queueing."""
        self._worker_active = active
        if active:
            if self._worker_was_idle:
                self.notify(t("worker.took_over"))
            self.query_one("#worker-banner").add_class("hidden")
        else:
            self._worker_was_idle = True
            banner = self.query_one("#worker-banner", Static)
            banner.update(f"⏸  {t('worker.idle')}")
            banner.remove_class("hidden")

    async def _reminder_tick(self) -> None:
        """Fire due reminders; roll recurring items and brief once a day."""
        try:
            fired = await reminders.fire_due()
            if self._last_roll != date.today():
                recurrence.roll()
                self._last_roll = date.today()
            if fired:
                await self._refresh_current()
            await self._maybe_brief()
            await self._maybe_nudge_cleanup()
        except Exception:  # noqa: BLE001 — background tick must survive
            log.exception("reminder tick failed")

    async def _maybe_brief(self) -> None:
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
        self.notify(t("chat.kind.briefing"))
        await self._refresh_current()

    async def _maybe_nudge_cleanup(self) -> None:
        today = date.today()
        if self._cleanup_nudged == today or not cleanup.is_due():
            return
        self._cleanup_nudged = today
        await reminders.notify(t("nav.cleanup"), t("cleanup.due"))
        self.notify(t("cleanup.due"), severity="warning")

    # --- ollama startup check ----------------------------------------------

    def action_recheck_ollama(self) -> None:
        self._check_ollama()

    def _check_ollama(self) -> None:
        base_url = settings_service.get("ollama_base_url") or "http://localhost:11434"
        configured = (
            settings_service.get("model_router"),
            settings_service.get("model_standard"),
            settings_service.get("model_quality"),
        )
        models = list(dict.fromkeys(m for m in configured if m))  # unique, order kept
        status = ollama_check.check(base_url, models)

        banner = self.query_one("#banner", Static)
        if status.ok:
            banner.add_class("hidden")
            return
        if not status.reachable:
            message = t("ollama.unreachable", url=base_url)
        else:
            message = t(
                "ollama.missing_models",
                models=", ".join(status.missing_models),
                commands="; ".join(f"ollama pull {m}" for m in status.missing_models),
            )
        banner.update(f"⚠  {message}")
        banner.remove_class("hidden")
