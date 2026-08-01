"""The Today dashboard — the GUI's one column, in the terminal.

Mirrors ui/views/today.py: the morning briefing on top, then the day plan as a
single timeline of the day's appointments and due tasks, then the resurfacing
questions. The timeline is the day's only list. It used to be two ("Heute
anstehend" and "Fällig heute"), which put every appointment and every due task
on the page twice; a task carries its status box in the timeline row instead,
so ticking it off works from the line itself.

The date and what the day holds are the view's subline, drawn by the shell's
page header — the same sentence the GUI puts under the title.

Day-plan generation runs in a thread (local inference takes 30-90 s) so the
event loop keeps redrawing.
"""

from __future__ import annotations

import asyncio
from datetime import date

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Label, ListItem, ListView, Markdown, Static

from mindunload.db.models import Item, ItemType
from mindunload.i18n import get_language, t
from mindunload.llm.client import LlmClient
from mindunload.services import assist
from mindunload.services import items as items_service
from mindunload.services import resurface
from mindunload.tui.screens.item_dialog import ItemDialog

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


class PlanRow(ListItem):
    """One line of the day: time, the entry, its category. An appointment is an
    anchor of the day and reads as one; a task carries its status box."""

    def __init__(self, item: Item) -> None:
        anchor = item.type is ItemType.APPOINTMENT
        clock = item.due_at.strftime("%H:%M")
        box = "" if anchor else ("[green][x][/green] " if item.done else "[ ] ")
        title = f"[strike dim]{item.title}[/strike dim]" if item.done else item.title
        head = f"[b]{clock} │[/b]" if anchor else f"[dim]{clock} │[/dim]"
        tail = f"  [dim]{item.category}[/dim]" if item.category else ""
        super().__init__(Static(f"{head} {box}{title}{tail}"))
        self.item_id = item.id
        self.item_type = item.type


class TodayView(VerticalScroll):
    """Scrollable dashboard. Sections are rebuilt wholesale on refresh —
    the data is small enough that diffing would only add bugs."""

    BINDINGS = [
        ("p", "day_plan", t("today.plan.create")),
        ("b", "briefing", t("today.briefing.new")),
        ("space", "toggle_done", t("item.done")),
        ("enter", "edit", t("item.edit")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self, client: LlmClient) -> None:
        super().__init__(id="today")
        self.client = client
        self.day_plan: str | None = None
        self.plan_error: str | None = None
        self.plan_running = False
        self.briefing_running = False
        self.subtitle = ""
        # The view is refreshed from several sides at once — its own mount, the
        # shell's view switch, the outbox worker. Rebuilding a list means
        # clearing it and filling it again, and two of those interleaved leave
        # the day on the page twice.
        self._rebuilding = asyncio.Lock()

    def compose(self) -> ComposeResult:
        yield Markdown("", id="briefing", classes="card hidden")
        yield Label(t("today.plan"), classes="section")
        yield Static(f"[dim]{t('today.plan.subtitle')}[/dim]", classes="hint")
        yield ListView(id="plan-list")
        yield Static(t("today.empty"), id="today-empty", classes="empty hidden")
        yield Static("", id="plan-status", classes="hint")
        yield Markdown("", id="plan", classes="card hidden")
        yield Label(t("resurface.title"), classes="section hidden", id="resurface-title")
        yield VerticalScroll(id="resurface", classes="hidden")

    async def on_mount(self) -> None:
        await self.refresh_view()

    # --- rendering ---------------------------------------------------------

    async def refresh_view(self) -> None:
        async with self._rebuilding:
            data = items_service.list_today()
            self.subtitle = self._subtitle(data)
            await self._render_briefing()
            await self._render_plan_list(data)
            await self._render_plan()
            await self._render_resurface()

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

    def _toggle(self, selector: str, visible: bool) -> None:
        self.query_one(selector).set_class(not visible, "hidden")

    async def _render_plan_list(self, data: dict) -> None:
        view = self.query_one("#plan-list", ListView)
        index = view.index
        entries = sorted(
            [i for i in data["appointments"] + data["tasks"] if i.due_at is not None],
            key=lambda i: i.due_at,
        )
        await view.clear()
        # awaited, so the rows are really mounted when refresh_view() returns
        await view.extend([PlanRow(item) for item in entries])
        self._toggle("#plan-list", bool(entries))
        self._toggle("#today-empty", not entries)
        if entries:
            view.index = min(index or 0, len(entries) - 1)

    async def _render_briefing(self) -> None:
        briefing = assist.latest_briefing()
        widget = self.query_one("#briefing", Markdown)
        if briefing is None:
            widget.add_class("hidden")
            return
        text, created_at = briefing
        head = f"### {t('chat.kind.briefing')} · {created_at.strftime('%H:%M')}"
        if self.briefing_running:
            head = f"### {t('chat.kind.briefing')} · {t('today.plan.running')}"
        await widget.update(f"{head}\n\n{text}")
        widget.remove_class("hidden")

    async def _render_plan(self) -> None:
        status = self.query_one("#plan-status", Static)
        plan = self.query_one("#plan", Markdown)
        if self.plan_running:
            status.update(t("today.plan.running"))
        elif self.plan_error:
            status.update(f"[red]{t('today.plan.failed', error=self.plan_error)}[/red]")
        elif self.day_plan:
            status.update("")
        else:
            status.update(f"[dim]{t('today.plan.hint')}[/dim]")
        if self.day_plan and not self.plan_running:
            await plan.update(self.day_plan)
            plan.remove_class("hidden")
        else:
            plan.add_class("hidden")

    async def _render_resurface(self) -> None:
        container = self.query_one("#resurface", VerticalScroll)
        await container.remove_children()
        items = resurface.due()
        self._toggle("#resurface", bool(items))
        self._toggle("#resurface-title", bool(items))
        for item in items:
            await container.mount(
                Static(f"[b]{item.title}[/b]\n[dim]{t('resurface.question')}[/dim]", classes="resurface-item"),
                Horizontal(
                    Button(t("resurface.done"), id=f"rs-done-{item.id}", variant="success", compact=True),
                    Button(t("resurface.later"), id=f"rs-later-{item.id}", compact=True),
                    Button(t("resurface.discard"), id=f"rs-discard-{item.id}", variant="error", compact=True),
                    classes="resurface-actions",
                ),
            )

    # --- actions -----------------------------------------------------------

    def focus_list(self) -> None:
        self.query_one("#plan-list", ListView).focus()

    def _selected(self) -> PlanRow | None:
        row = self.query_one("#plan-list", ListView).highlighted_child
        return row if isinstance(row, PlanRow) else None

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if not event.button.id or not event.button.id.startswith("rs-"):
            return
        _, action, item_id = event.button.id.split("-", 2)
        {"done": resurface.mark_done, "later": resurface.later, "discard": resurface.discard}[action](int(item_id))
        await self.refresh_view()

    async def action_toggle_done(self) -> None:
        """The timeline is the only place the day is listed, so a task has to be
        tickable from its line — as it is in the GUI's row."""
        row = self._selected()
        if row is None or row.item_type is ItemType.APPOINTMENT:
            return
        item = items_service.get(row.item_id)
        if item is not None:
            items_service.set_done(item.id, not item.done)
            await self.refresh_view()

    def action_edit(self) -> None:
        row = self._selected()
        if row is None:
            return
        item = items_service.get(row.item_id)
        if item is not None:
            self.app.push_screen(ItemDialog(item=item), lambda saved: self.run_worker(self.refresh_view()))

    async def on_list_view_selected(self, event: ListView.Selected) -> None:
        if event.list_view.id != "plan-list":
            return
        event.stop()
        self.action_edit()

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    def action_briefing(self) -> None:
        if self.briefing_running:
            return
        self.briefing_running = True
        self.run_worker(self._run_briefing(), exclusive=True, group="briefing")

    async def _run_briefing(self) -> None:
        await self._render_briefing()
        try:
            text = await asyncio.to_thread(assist.briefing_text, self.client)
            assist.store_briefing(text)
        except Exception as error:  # noqa: BLE001 — surfaced, must not crash the app
            self.plan_error = f"{type(error).__name__}: {error}"
        finally:
            self.briefing_running = False
        await self.refresh_view()

    def action_day_plan(self) -> None:
        if self.plan_running:
            return
        self.plan_running = True
        self.plan_error = None
        self.run_worker(self._run_plan(), exclusive=True)

    async def _run_plan(self) -> None:
        await self._render_plan()
        try:
            self.day_plan = await asyncio.to_thread(assist.day_plan_text, self.client)
        except Exception as error:  # noqa: BLE001 — surfaced in the view, must not kill the app
            self.day_plan = None
            self.plan_error = f"{type(error).__name__}: {error}"
        finally:
            self.plan_running = False
        await self._render_plan()
