"""TUI shell: sidebar navigation, page header, view container, Ollama banner.

Owns the background work that outlives a single view — the outbox worker and
the reminder/briefing loop — exactly as ui/app.py does for the GUI.

The shell is built to the same plan as the GUI's (ui/app.py, ui/shell.py), so
the two frontends are the same application in two media rather than two
programs: chat sits above the groups as the capture entry point, PLANEN /
DENKEN / SYSTEM group the destinations, every list entry carries its live
count, and the page header states the view's title, its subline and the model
in use. What differs is only what a terminal cannot do — no window chrome, and
the header's search is a field you jump into with `/` instead of one you click.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date

from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Footer, Header, Input, ListItem, ListView, Static

from mindunload import worker
from mindunload.db.models import ItemType
from mindunload.i18n import t
from mindunload.llm.client import default_client
from mindunload.services import assist, ollama_check, recurrence, reminders
from mindunload.services import items as items_service
from mindunload.services import settings as settings_service
from mindunload.tui.screens.item_dialog import ItemDialog
from mindunload.tui.views.appointments import AppointmentsView
from mindunload.tui.views.chat import ChatView
from mindunload.tui.views.inference_view import InferenceView
from mindunload.tui.views.items_list import ItemsListView
from mindunload.tui.views.settings_view import SettingsView
from mindunload.tui.views.today import TodayView

log = logging.getLogger(__name__)

# Same policy as the GUI: a briefing that keeps failing (Ollama down at the
# start of the day) is retried a few times, then dropped for the day.
BRIEFING_MAX_ATTEMPTS = 3

REMINDER_INTERVAL_SECONDS = 60

# (nav key, widget id, group) in the GUI's sidebar order. Chat carries no group:
# it is how entries get in, not one of the places they end up, so it stands
# above the headings.
NAV: list[tuple[str, str, str]] = [
    ("nav.chat", "chat", ""),
    ("nav.today", "today", "nav.group.plan"),
    ("nav.appointments", "appointments-view", "nav.group.plan"),
    ("nav.tasks", "tasks", "nav.group.plan"),
    ("nav.ideas", "ideas", "nav.group.think"),
    ("nav.goals", "goals", "nav.group.think"),
    ("nav.wiki", "wiki", "nav.group.think"),
    ("nav.inference", "inference-view", "nav.group.system"),
    ("nav.settings", "settings-view", "nav.group.system"),
]

# Which sidebar entries carry a live count — the GUI's COUNTED, unchanged: chat,
# today and the system group have nothing meaningful to count.
COUNTED = {
    "nav.appointments": ItemType.APPOINTMENT,
    "nav.tasks": ItemType.TASK,
    "nav.ideas": ItemType.IDEA,
    "nav.goals": ItemType.GOAL,
    "nav.wiki": ItemType.NOTE,
}


class NavRow(ListItem):
    """One destination. Keeps its label so the count can be redrawn in place."""

    def __init__(self, index: int, key: str) -> None:
        super().__init__(Static(t(key)), id=key.replace(".", "-"))
        self.nav_index = index
        self.nav_key = key

    def set_count(self, count: int | None) -> None:
        label = t(self.nav_key)
        if count:
            label = f"{label}  [dim]{count}[/dim]"
        self.query_one(Static).update(label)


class NavGroup(ListItem):
    """A section heading that happens to live in the same list. Never selected:
    the highlight steps over it in whichever direction it arrived from."""

    def __init__(self, key: str) -> None:
        super().__init__(Static(t(key).upper(), classes="nav-group"))
        self.nav_index = None


class MindUnloadApp(App):
    CSS_PATH = "app.tcss"
    TITLE = t("app.title")

    BINDINGS = [
        ("ctrl+q", "quit", t("action.quit")),
        ("escape", "focus_nav", t("action.sidebar")),
        ("ctrl+n", "new_item", t("item.new")),
        ("ctrl+b", "toggle_sidebar", t("action.sidebar.toggle")),
        ("slash", "search", t("shell.search")),
        ("f5", "recheck_ollama", t("ollama.recheck")),
    ]

    def __init__(self, run_worker_loop: bool = True) -> None:
        super().__init__()
        self.client = default_client()
        self.run_worker_loop = run_worker_loop
        self._briefing_attempts: tuple[date, int] | None = None
        self._last_roll: date | None = None
        self._worker_active: bool | None = None
        self._worker_was_idle = False  # only announce a takeover after an idle phase
        self._last_row = 0  # which way the sidebar highlight was travelling
        # (nav key, widget id) in sidebar order — the single source of truth for
        # navigation, so adding a view means adding one line to NAV and one to
        # _views().
        self.nav = [(key, widget_id) for key, widget_id, _group in NAV]
        # Sidebar order including the group headings: row → nav index, None on a
        # heading. Navigation is indexed by view, the list by row.
        self._rows: list[int | None] = []
        group = ""
        for index, (_key, _widget_id, entry_group) in enumerate(NAV):
            if entry_group and entry_group != group:
                self._rows.append(None)
            group = entry_group
            self._rows.append(index)

    def _views(self) -> list:
        return [
            ChatView(),
            TodayView(self.client),
            AppointmentsView(),
            ItemsListView(ItemType.TASK, "tasks"),
            ItemsListView(ItemType.IDEA, "ideas"),
            ItemsListView(ItemType.GOAL, "goals"),
            ItemsListView(ItemType.NOTE, "wiki"),
            InferenceView(),
            SettingsView(on_saved=self._on_settings_saved),
        ]

    def _nav_rows(self) -> list[ListItem]:
        rows: list[ListItem] = []
        group = ""
        for index, (key, _widget_id, entry_group) in enumerate(NAV):
            if entry_group and entry_group != group:
                rows.append(NavGroup(entry_group))
            group = entry_group
            rows.append(NavRow(index, key))
        return rows

    def row_of(self, index: int) -> int:
        """The sidebar row a view sits in — the headings shift them down."""
        return self._rows.index(index)

    def compose(self) -> ComposeResult:
        yield Header()
        yield Static("", id="banner", classes="hidden")
        yield Static("", id="worker-banner", classes="hidden")
        with Horizontal(id="body"):
            yield ListView(*self._nav_rows(), id="nav")
            with Vertical(id="content"):
                # The GUI's page header: the view's title and subline on the
                # left, the model in use on the right, the search field below.
                with Horizontal(id="page-head"):
                    yield Static("", id="page-title")
                    yield Static("", id="page-model")
                yield Input(placeholder=t("shell.search"), id="search", disabled=True)
                yield from self._views()
        yield Footer()

    def on_mount(self) -> None:
        today = next(i for i, (key, _wid) in enumerate(self.nav) if key == "nav.today")
        self._show(today)
        self.query_one("#nav", ListView).index = self.row_of(today)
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
        # A view switch drops the query with the view, as the GUI's header does:
        # a search typed in "Aufgaben" must not silently filter "Ideen".
        search = self.query_one("#search", Input)
        view = self.query_one(f"#{active_id}")
        searchable = hasattr(view, "apply_search")
        if search.value:
            search.value = ""
        search.disabled = not searchable
        search.set_class(not searchable, "hidden")
        self._update_header()
        self._update_counts()
        self.run_worker(self._refresh_current(), exclusive=True, group="refresh")

    def _update_header(self) -> None:
        """Title and subline of the active view, plus the model in use — the
        GUI's PageHeader and its model chip, on two widgets instead of five."""
        view = self._active_view()
        name = t(self.nav[self._active_index()][0])
        subtitle = getattr(view, "subtitle", "") or ""
        self.query_one("#page-title", Static).update(
            f"[b]{name}[/b]  [dim]{subtitle}[/dim]" if subtitle else f"[b]{name}[/b]"
        )
        self.query_one("#page-model", Static).update(f"[dim]{self._model_label()}[/dim]")

    def _model_label(self) -> str:
        model = settings_service.get("model_standard") or settings_service.get("model_router")
        return t("shell.model.local", model=model) if model else t("shell.model.none")

    def _update_counts(self) -> None:
        counts = {key: len(items_service.list_active(kind)) for key, kind in COUNTED.items()}
        for row in self.query("#nav NavRow").results(NavRow):
            row.set_count(counts.get(row.nav_key))

    def _active_index(self) -> int:
        for index, (_key, widget_id) in enumerate(self.nav):
            if not self.query_one(f"#{widget_id}").has_class("hidden"):
                return index
        return 0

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
        if event.list_view.id != "nav" or event.item is None:
            return
        row = event.list_view.index or 0
        index = self._rows[row]
        if index is None:  # a group heading — carry on the way we came
            step = 1 if row >= self._last_row else -1
            target = row + step
            if 0 <= target < len(self._rows):
                event.list_view.index = target
            return
        self._last_row = row
        self._show(index)

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id == "nav":
            index = self._rows[event.list_view.index or 0]
            if index is not None:
                self._enter_view(index)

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
        # Leaving the search field drops the query with it, so Escape always
        # gets you back to the unfiltered list.
        search = self.query_one("#search", Input)
        if self.focused is search and search.value:
            search.value = ""
        self.query_one("#nav", ListView).focus()

    def action_search(self) -> None:
        """`/` jumps into the header's search field — the GUI's search box,
        reached with a key instead of the mouse."""
        search = self.query_one("#search", Input)
        if not search.disabled:
            search.focus()

    def on_input_changed(self, event: Input.Changed) -> None:
        if event.input.id != "search":
            return
        view = self._active_view()
        handler = getattr(view, "apply_search", None)
        if handler is not None:
            handler(event.value)

    async def _refresh_current(self) -> None:
        view = self._active_view()
        if view is not None and hasattr(view, "refresh_view"):
            await view.refresh_view()
        # The subline is data (Today counts the day, the lists their entries),
        # so it is redrawn with the view rather than only on a switch.
        self._update_header()
        self._update_counts()

    def action_toggle_sidebar(self) -> None:
        self.query_one("#nav").toggle_class("hidden")

    def _on_settings_saved(self) -> None:
        self._update_header()  # the model chip follows the setting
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
