"""Appointments view: week tiles under month headers, free days visible (§2)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

import flet as ft

from workplanner.db.models import Item, ItemType
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.ui.format import WEEKDAYS
from workplanner.ui.item_dialog import ItemDialog

MIN_WEEKS = 5

MONTH_NAMES = {
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
           "August", "September", "Oktober", "November", "Dezember"],
    "en": ["January", "February", "March", "April", "May", "June", "July",
           "August", "September", "October", "November", "December"],
}


class AppointmentsView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.list_view = ft.ListView(expand=True, spacing=10, padding=14)
        self.control = ft.Column([self.list_view], expand=True)

    def refresh(self) -> None:
        appointments = [
            item for item in items_service.list_active(ItemType.APPOINTMENT) if item.due_at is not None
        ]
        by_day: dict[date, list[Item]] = {}
        for item in appointments:
            by_day.setdefault(item.due_at.date(), []).append(item)

        today = date.today()
        start_monday = today - timedelta(days=today.weekday())
        last = max([item.due_at.date() for item in appointments], default=today)
        weeks = max(MIN_WEEKS, (last - start_monday).days // 7 + 1)

        lang = get_language()
        controls: list[ft.Control] = []
        current_month = None
        for week_index in range(weeks):
            monday = start_monday + timedelta(weeks=week_index)
            if (monday.year, monday.month) != current_month:
                current_month = (monday.year, monday.month)
                controls.append(
                    ft.Text(
                        f"{MONTH_NAMES.get(lang, MONTH_NAMES['en'])[monday.month - 1]} {monday.year}",
                        size=18,
                        weight=ft.FontWeight.BOLD,
                    )
                )
            controls.append(self._week_tile(monday, by_day, today, lang))
        self.list_view.controls = controls
        if self.list_view.page is not None:
            self.list_view.update()

    def open_new_dialog(self) -> None:
        ItemDialog(self.page, on_saved=self.refresh, default_type=ItemType.APPOINTMENT).open()

    def _week_tile(self, monday: date, by_day: dict[date, list[Item]], today: date, lang: str) -> ft.Control:
        week_number = monday.isocalendar()[1]
        header = ft.Text(
            f"{t('week.label', week=week_number)} · "
            f"{monday.strftime('%d.%m.')}–{(monday + timedelta(days=6)).strftime('%d.%m.')}",
            weight=ft.FontWeight.BOLD,
            size=13,
        )
        rows: list[ft.Control] = [header]
        for day_offset in range(7):
            day = monday + timedelta(days=day_offset)
            day_label = ft.Text(
                f"{WEEKDAYS[lang][day.weekday()]} {day.strftime('%d.%m.')}",
                width=90,
                size=13,
                weight=ft.FontWeight.BOLD if day == today else None,
                color=ft.Colors.PRIMARY if day == today else None,
            )
            entries = by_day.get(day, [])
            if entries:
                chips = ft.Column(
                    [
                        ft.TextButton(
                            (f"{item.due_at.strftime('%H:%M')} " if item.due_at.strftime('%H:%M') != '00:00' else "")
                            + item.title,
                            on_click=lambda e, item_id=item.id: self._edit(item_id),
                        )
                        for item in entries
                    ],
                    spacing=0,
                    tight=True,
                )
            else:
                chips = ft.Text(t("week.free_day"), color=ft.Colors.OUTLINE, size=13)
            rows.append(ft.Row([day_label, chips], vertical_alignment=ft.CrossAxisAlignment.START))
        return ft.Card(ft.Container(ft.Column(rows, spacing=2, tight=True), padding=12))

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()
