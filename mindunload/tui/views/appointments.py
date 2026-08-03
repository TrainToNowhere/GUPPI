"""Appointments, one week at a time — the GUI's week view in the terminal.

ui/views/appointments.py draws a week grid: an hour gutter, seven day columns,
each appointment a block at its time. A terminal has no pixels to place a block
in, so the week is a list of its days instead — but it is the *same* week: the
same range, stepped with the same controls (`,` / `.` for the week before and
after, `t` back to this one), the same count in the header, and free days kept
visible so an empty Thursday reads as an empty Thursday (§2).

Enter on an appointment edits it; Enter on a free day creates one on that date.
"""

from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import ListItem, ListView, Static

from mindunload.db.models import Item, ItemType
from mindunload.i18n import get_language, t
from mindunload.services import agenda
from mindunload.services import items as items_service
from mindunload.tui.screens.item_dialog import ItemDialog
from mindunload.ui.format import WEEKDAYS

DEFAULT_HOUR = 9  # a new appointment on a free day starts here, as in the GUI

MONTH_NAMES = {
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
           "August", "September", "Oktober", "November", "Dezember"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}


def _monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


class DayRow(ListItem):
    """One day. Carries the appointment it shows, or None for a free day."""

    def __init__(self, day: date, item: Item | None, today: date, lang: str) -> None:
        label = f"{WEEKDAYS[lang][day.weekday()]} {day.strftime('%d.%m.')}"
        head = f"[b]{label}[/b]" if day == today else f"[dim]{label}[/dim]"
        if item is None:
            body = f"[dim]{t('week.free_day')}[/dim]"
        else:
            clock = item.due_at.strftime("%H:%M")
            span = clock if clock != "00:00" else ""
            # An appointment with an end is drawn at its real length in the GUI;
            # here the length is the only thing a line can show of it.
            if item.end_at is not None and span:
                span = f"{span}–{item.end_at.strftime('%H:%M')}"
            body = (f"{span} " if span else "") + item.title
            if item.category:
                body += f"  [dim]{item.category}[/dim]"
        super().__init__(Static(f"{head}  {body}"))
        self.day = day
        self.item_id = item.id if item is not None else None


class MonthHeader(ListItem):
    """Not selectable — a heading that happens to live in the same list."""

    def __init__(self, text: str) -> None:
        super().__init__(Static(text, classes="section"))
        self.day = None
        self.item_id = None


class AppointmentsView(Vertical):
    BINDINGS = [
        ("enter", "open", t("item.edit")),
        ("comma", "previous_week", t("week.prev")),
        ("full_stop", "next_week", t("week.next")),
        ("t", "this_week", t("week.this")),
        ("n", "new", t("item.new")),
        ("a", "archive", t("item.archive")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self) -> None:
        super().__init__(id="appointments-view")
        self.subtitle = t("appointments.subtitle")
        self.monday = _monday_of(date.today())
        self.query = ""
        # Two refreshes interleaved (mount, view switch, the outbox worker)
        # would clear and fill the week twice — every day on screen twice.
        self._rebuilding = asyncio.Lock()

    def compose(self) -> ComposeResult:
        yield Static("", id="week-head", classes="hint")
        yield ListView(id="weeks")

    async def on_mount(self) -> None:
        await self.refresh_view()

    def focus_list(self) -> None:
        self.query_one("#weeks", ListView).focus()

    def apply_search(self, query: str) -> None:
        self.query = query.strip()
        self.run_worker(self.refresh_view())

    async def refresh_view(self) -> None:
        async with self._rebuilding:
            await self._rebuild()

    async def _rebuild(self) -> None:
        view = self.query_one("#weeks", ListView)
        index = view.index
        start = datetime.combine(self.monday, time.min)
        end = start + timedelta(days=7)
        items = [
            i
            for i in agenda.list_between(start, end)
            if i.type is ItemType.APPOINTMENT and i.due_at is not None
        ]
        if self.query:
            needle = self.query.casefold()
            items = [i for i in items if needle in i.title.casefold()]

        by_day: dict[date, list[Item]] = {}
        for item in items:
            by_day.setdefault(item.due_at.date(), []).append(item)

        today = date.today()
        lang = get_language()
        sunday = self.monday + timedelta(days=6)
        month = MONTH_NAMES.get(lang, MONTH_NAMES["en"])[self.monday.month - 1]
        self.query_one("#week-head", Static).update(
            f"[b]{self.monday.strftime('%d.%m.')} – {sunday.strftime('%d.%m.%Y')}[/b]  "
            f"[dim]{t('week.label', week=self.monday.isocalendar()[1])} · "
            f"{t('week.count', n=len(items))}[/dim]"
        )

        rows: list[ListItem] = [MonthHeader(f"{month} {self.monday.year}")]
        for offset in range(7):
            day = self.monday + timedelta(days=offset)
            entries = sorted(by_day.get(day, []), key=lambda i: i.due_at)
            if entries:
                rows += [DayRow(day, item, today, lang) for item in entries]
            else:
                rows.append(DayRow(day, None, today, lang))

        await view.clear()
        await view.extend(rows)
        # Land on a day, not on the month heading above it.
        first_day = next((i for i, row in enumerate(rows) if isinstance(row, DayRow)), 0)
        view.index = min(index if index is not None else first_day, len(rows) - 1)

    # --- week navigation ---------------------------------------------------

    async def _go(self, monday: date) -> None:
        self.monday = monday
        self.query_one("#weeks", ListView).index = None
        await self.refresh_view()

    async def action_previous_week(self) -> None:
        await self._go(self.monday - timedelta(weeks=1))

    async def action_next_week(self) -> None:
        await self._go(self.monday + timedelta(weeks=1))

    async def action_this_week(self) -> None:
        await self._go(_monday_of(date.today()))

    # --- actions -----------------------------------------------------------

    async def _reload(self) -> None:
        await self.refresh_view()

    def _current(self) -> ListItem | None:
        return self.query_one("#weeks", ListView).highlighted_child

    def action_open(self) -> None:
        row = self._current()
        if row is None or getattr(row, "day", None) is None:
            return
        if row.item_id is not None:
            item = items_service.get(row.item_id)
            if item is not None:
                self.app.push_screen(ItemDialog(item=item), lambda saved: self.run_worker(self._reload()))
            return
        # free day → create an appointment there, 9:00 as the GUI's picker does
        self.app.push_screen(
            ItemDialog(
                default_type=ItemType.APPOINTMENT,
                default_due=datetime.combine(row.day, time(DEFAULT_HOUR, 0)),
            ),
            lambda saved: self.run_worker(self._reload()),
        )

    async def action_archive(self) -> None:
        """Delete the appointment on the row — archiving it, as everywhere else
        in the app (services/items.py: "Deleting means archiving"), so a week
        cleared by mistake is not gone. A free day has nothing to delete."""
        row = self._current()
        item_id = getattr(row, "item_id", None) if row is not None else None
        if item_id is None:
            return
        items_service.archive(item_id)
        await self.refresh_view()
        self.notify(t("item.archived"))

    def action_new(self) -> None:
        self.app.push_screen(
            ItemDialog(default_type=ItemType.APPOINTMENT), lambda saved: self.run_worker(self._reload())
        )

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        event.stop()
        self.action_open()
