"""Appointments: week blocks under month headers, free days stay visible (§2).

Same layout rule as the GUI, but every day is a row you can act on: Enter on an
appointment edits it, Enter on a free day creates one on that date.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from textual.app import ComposeResult
from textual.containers import Vertical
from textual.widgets import ListItem, ListView, Static

from workplanner.db.models import Item, ItemType
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.tui.screens.item_dialog import ItemDialog
from workplanner.ui.format import WEEKDAYS

MIN_WEEKS = 5

MONTH_NAMES = {
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
           "August", "September", "Oktober", "November", "Dezember"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}


class DayRow(ListItem):
    """One day. Carries the appointment it shows, or None for a free day."""

    def __init__(self, day: date, item: Item | None, today: date, lang: str) -> None:
        label = f"{WEEKDAYS[lang][day.weekday()]} {day.strftime('%d.%m.')}"
        head = f"[b]{label}[/b]" if day == today else f"[dim]{label}[/dim]"
        if item is None:
            body = f"[dim]{t('week.free_day')}[/dim]"
        else:
            clock = item.due_at.strftime("%H:%M")
            body = (f"{clock} " if clock != "00:00" else "") + item.title
        super().__init__(Static(f"{head}  {body}"))
        self.day = day
        self.item_id = item.id if item is not None else None


class MonthHeader(ListItem):
    """Not selectable — a heading that happens to live in the same list."""

    def __init__(self, text: str) -> None:
        super().__init__(Static(text, classes="section"))
        self.day = None
        self.item_id = None


class WeekHeader(ListItem):
    def __init__(self, text: str) -> None:
        super().__init__(Static(text, classes="week-header"))
        self.day = None
        self.item_id = None


class AppointmentsView(Vertical):
    BINDINGS = [
        ("enter", "open", t("item.edit")),
        ("n", "new", t("item.new")),
        ("r", "refresh_view", t("action.refresh")),
    ]

    def __init__(self) -> None:
        super().__init__(id="appointments-view")

    def compose(self) -> ComposeResult:
        yield ListView(id="weeks")

    async def on_mount(self) -> None:
        await self.refresh_view()

    def focus_list(self) -> None:
        self.query_one("#weeks", ListView).focus()

    async def refresh_view(self) -> None:
        view = self.query_one("#weeks", ListView)
        index = view.index
        appointments = [i for i in items_service.list_active(ItemType.APPOINTMENT) if i.due_at is not None]
        by_day: dict[date, list[Item]] = {}
        for item in appointments:
            by_day.setdefault(item.due_at.date(), []).append(item)

        today = date.today()
        start_monday = today - timedelta(days=today.weekday())
        last = max([item.due_at.date() for item in appointments], default=today)
        weeks = max(MIN_WEEKS, (last - start_monday).days // 7 + 1)
        lang = get_language()

        rows: list[ListItem] = []
        current_month = None
        for week_index in range(weeks):
            monday = start_monday + timedelta(weeks=week_index)
            if (monday.year, monday.month) != current_month:
                current_month = (monday.year, monday.month)
                rows.append(MonthHeader(f"{MONTH_NAMES.get(lang, MONTH_NAMES['en'])[monday.month - 1]} {monday.year}"))
            sunday = monday + timedelta(days=6)
            rows.append(
                WeekHeader(
                    f"{t('week.label', week=monday.isocalendar()[1])} · "
                    f"{monday.strftime('%d.%m.')}–{sunday.strftime('%d.%m.')}"
                )
            )
            for offset in range(7):
                day = monday + timedelta(days=offset)
                entries = sorted(by_day.get(day, []), key=lambda i: i.due_at)
                if entries:
                    rows += [DayRow(day, item, today, lang) for item in entries]
                else:
                    rows.append(DayRow(day, None, today, lang))

        await view.clear()
        await view.extend(rows)
        if rows:
            # Land on a day, not on the month/week heading above it.
            first_day = next((i for i, row in enumerate(rows) if isinstance(row, DayRow)), 0)
            view.index = min(index if index is not None else first_day, len(rows) - 1)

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
        # free day → create an appointment there, 9:00 as the GUI's time picker does
        self.app.push_screen(
            ItemDialog(default_type=ItemType.APPOINTMENT, default_due=datetime.combine(row.day, time(9, 0))),
            lambda saved: self.run_worker(self._reload()),
        )

    def action_new(self) -> None:
        self.app.push_screen(
            ItemDialog(default_type=ItemType.APPOINTMENT), lambda saved: self.run_worker(self._reload())
        )

    async def action_refresh_view(self) -> None:
        await self.refresh_view()

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        event.stop()
        self.action_open()
