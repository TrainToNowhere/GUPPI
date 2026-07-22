"""Today dashboard: briefing, today's appointments, due tasks, day plan, resurfacing.

Mirrors ui/views/today.py; the data comes from the same services, only the
rendering differs. Day-plan generation runs in a thread (local inference takes
30-90 s) so the event loop keeps redrawing.
"""

from __future__ import annotations

import asyncio

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.widgets import Button, Label, ListItem, ListView, Markdown, Static

from workplanner.db.models import Item
from workplanner.i18n import get_language, t
from workplanner.llm.client import LlmClient
from workplanner.services import assist
from workplanner.services import items as items_service
from workplanner.services import resurface
from workplanner.ui.format import due_label


class ItemRow(ListItem):
    """A list row that remembers which item it stands for."""

    def __init__(self, item: Item) -> None:
        subtitle = " · ".join(p for p in (due_label(item.due_at, get_language()), item.category) if p)
        label = f"[b]{item.title}[/b]\n[dim]{subtitle}[/dim]" if subtitle else f"[b]{item.title}[/b]"
        super().__init__(Static(label))
        self.item_id = item.id


class TodayView(VerticalScroll):
    """Scrollable dashboard. Sections are rebuilt wholesale on refresh —
    the data is small enough that diffing would only add bugs."""

    BINDINGS = [
        ("p", "day_plan", t("today.plan.create")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self, client: LlmClient) -> None:
        super().__init__(id="today")
        self.client = client
        self.day_plan: str | None = None
        self.plan_error: str | None = None
        self.plan_running = False

    def compose(self) -> ComposeResult:
        yield Markdown("", id="briefing", classes="card hidden")
        yield Label(t("today.appointments"), classes="section hidden", id="appointments-title")
        yield ListView(id="appointments", classes="hidden")
        yield Label(t("today.tasks"), classes="section hidden", id="tasks-title")
        yield ListView(id="tasks", classes="hidden")
        yield Static(t("today.empty"), id="today-empty", classes="empty hidden")
        yield Label(t("today.plan"), classes="section")
        yield Static("", id="plan-status", classes="hint")
        yield Markdown("", id="plan", classes="card hidden")
        yield Label(t("resurface.title"), classes="section hidden", id="resurface-title")
        yield VerticalScroll(id="resurface", classes="hidden")

    async def on_mount(self) -> None:
        await self.refresh_view()

    # --- rendering ---------------------------------------------------------

    async def refresh_view(self) -> None:
        data = items_service.list_today()
        await self._render_briefing()
        await self._render_list("appointments", data["appointments"])
        await self._render_list("tasks", data["tasks"])
        self._toggle("#today-empty", not data["appointments"] and not data["tasks"])
        await self._render_plan()
        await self._render_resurface()

    def _toggle(self, selector: str, visible: bool) -> None:
        self.query_one(selector).set_class(not visible, "hidden")

    async def _render_list(self, name: str, items: list[Item]) -> None:
        view = self.query_one(f"#{name}", ListView)
        await view.clear()
        # awaited, so the rows are really mounted when refresh_view() returns
        await view.extend([ItemRow(item) for item in items])
        if items:
            view.index = 0
        self._toggle(f"#{name}", bool(items))
        self._toggle(f"#{name}-title", bool(items))

    async def _render_briefing(self) -> None:
        briefing = assist.latest_briefing()
        widget = self.query_one("#briefing", Markdown)
        if briefing is None:
            widget.add_class("hidden")
            return
        text, _created_at = briefing
        await widget.update(f"### {t('chat.kind.briefing')}\n\n{text}")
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

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if not event.button.id or not event.button.id.startswith("rs-"):
            return
        _, action, item_id = event.button.id.split("-", 2)
        {"done": resurface.mark_done, "later": resurface.later, "discard": resurface.discard}[action](int(item_id))
        await self.refresh_view()

    async def action_refresh_view(self) -> None:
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
