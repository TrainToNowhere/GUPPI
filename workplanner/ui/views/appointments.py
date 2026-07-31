"""Appointments as a week grid, built to `mockup/`.

An hour gutter down the left, seven day columns, and each appointment drawn as
a block at its time. Today's column is tinted and carries a line at the current
time, so "where am I in the week" is answered before anything is read.

An appointment with an end is drawn at its real length; one without falls back
to `DEFAULT_MINUTES`, so an open-ended entry still reads as a block.

Blocks that would sit on top of each other share the width instead: everything
that overlaps on screen forms a cluster, the cluster is split into as many
lanes as it needs, and the lanes divide the column between them. Two entries at
the same hour end up half a column wide each, side by side — the way a calendar
draws them. The lanes are computed on the *drawn* geometry, not on the times,
so two entries whose blocks touch because of the minimum height are separated
too.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

import flet as ft

from workplanner.db.models import Item, ItemType
from workplanner.i18n import get_language, t
from workplanner.services import agenda
from workplanner.services import items as items_service
from workplanner.ui import theme
from workplanner.ui.format import WEEKDAYS
from workplanner.ui.item_dialog import ItemDialog
from workplanner.ui.shell import PrimaryAction

# The drawn window defaults to a working day but always widens to cover what is
# actually in the week — a grid that silently hides an appointment is worse
# than a tall one.
DEFAULT_START = 8
DEFAULT_END = 20
HOUR_HEIGHT = 58
GUTTER_WIDTH = 62
HEADER_HEIGHT = 52
DEFAULT_MINUTES = 60  # fallback length for an appointment with an open end
MIN_BLOCK_HEIGHT = 26
BLOCK_INSET = 3  # air between a block and the column edge
LANE_GAP = 2  # air between two blocks sharing an hour


class AppointmentsView:
    def __init__(self, page: ft.Page):
        self.page = page
        self.subtitle = t("appointments.subtitle")
        self.primary_action = PrimaryAction(
            label=t("appointments.new"),
            icon=ft.Icons.ADD,
            on_click=lambda e: self.open_new_dialog(),
        )
        self.query = ""
        self.monday = _monday_of(date.today())
        self.day_start = DEFAULT_START
        self.day_end = DEFAULT_END
        self.meta = theme.muted("", size=theme.SIZE_SMALL)
        self.range_label = ft.Text("", style=ft.TextStyle(size=theme.SIZE_H5, color=theme.TEXT))
        self.grid_host = ft.Container()
        self.control = ft.Container(
            ft.Column(
                [self._toolbar(), self.grid_host],
                spacing=theme.SPACE_4,
                expand=True,
                scroll=ft.ScrollMode.AUTO,
            ),
            padding=ft.padding.only(theme.SPACE_8, 0, theme.SPACE_8, theme.SPACE_8),
            expand=True,
        )

    # --- toolbar ----------------------------------------------------------

    def _toolbar(self) -> ft.Control:
        def step(icon: str, weeks: int) -> ft.Control:
            return ft.Container(
                ft.Icon(icon, size=16, color=theme.NEUTRAL_300),
                width=34,
                height=34,
                bgcolor=theme.SURFACE,
                border=ft.border.all(1, theme.NEUTRAL_900),
                border_radius=theme.RADIUS_MD,
                alignment=ft.alignment.center,
                on_click=lambda e: self._shift(weeks),
            )

        return ft.Row(
            [
                step(ft.Icons.CHEVRON_LEFT, -1),
                step(ft.Icons.CHEVRON_RIGHT, 1),
                theme.secondary_button(t("week.this"), on_click=lambda e: self._go_today()),
                self.range_label,
                ft.Container(expand=True),
                self.meta,
            ],
            spacing=theme.SPACE_3,
            vertical_alignment=ft.CrossAxisAlignment.CENTER,
        )

    def _shift(self, weeks: int) -> None:
        self.monday += timedelta(weeks=weeks)
        self.refresh()

    def _go_today(self) -> None:
        self.monday = _monday_of(date.today())
        self.refresh()

    # --- data -------------------------------------------------------------

    def refresh(self) -> None:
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

        self.day_start, self.day_end = _window_for(items)
        sunday = self.monday + timedelta(days=6)
        self.range_label.value = (
            f"{self.monday.strftime('%d.%m.')} – {sunday.strftime('%d.%m.%Y')}"
        )
        self.meta.value = t("week.count", n=len(items))
        self.grid_host.content = self._grid(by_day)
        if self.grid_host.page is not None:
            self.grid_host.update()
            self.range_label.update()
            self.meta.update()

    def on_search(self, query: str) -> None:
        self.query = query.strip()
        self.refresh()

    def open_new_dialog(self) -> None:
        ItemDialog(self.page, on_saved=self.refresh, default_type=ItemType.APPOINTMENT).open()

    # --- grid -------------------------------------------------------------

    def _grid(self, by_day: dict[date, list[Item]]) -> ft.Control:
        today = date.today()
        lang = get_language()
        hours = list(range(self.day_start, self.day_end))
        body_height = len(hours) * HOUR_HEIGHT

        gutter = ft.Column(
            [ft.Container(height=HEADER_HEIGHT)]
            + [
                ft.Container(
                    theme.muted(f"{hour}:00", size=theme.SIZE_META),
                    height=HOUR_HEIGHT,
                    alignment=ft.alignment.top_right,
                    padding=ft.padding.only(right=theme.SPACE_3),
                )
                for hour in hours
            ],
            spacing=0,
            tight=True,
            width=GUTTER_WIDTH,
        )

        columns = [
            self._day_column(
                self.monday + timedelta(days=offset), by_day, today, lang, body_height
            )
            for offset in range(7)
        ]
        return theme.card(
            ft.Row(
                [gutter] + columns,
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.START,
            ),
            padding=theme.SPACE_3,
        )

    def _day_column(
        self,
        day: date,
        by_day: dict[date, list[Item]],
        today: date,
        lang: str,
        body_height: int,
    ) -> ft.Control:
        is_today = day == today
        header = ft.Container(
            ft.Column(
                [
                    ft.Text(
                        WEEKDAYS[lang][day.weekday()].upper(),
                        style=ft.TextStyle(
                            size=theme.SIZE_KICKER,
                            color=theme.ACCENT if is_today else theme.TEXT_FAINT,
                            letter_spacing=theme.SIZE_KICKER * 0.12,
                        ),
                    ),
                    ft.Text(
                        str(day.day),
                        style=ft.TextStyle(
                            size=theme.SIZE_H5,
                            font_family=theme.FONT_HEADING,
                            color=theme.ACCENT if is_today else theme.TEXT,
                        ),
                    ),
                ],
                spacing=1,
                tight=True,
            ),
            height=HEADER_HEIGHT,
            padding=ft.padding.only(theme.SPACE_3, theme.SPACE_2, 0, 0),
        )

        # The hour lines, then the day's blocks on top of them.
        lines = ft.Column(
            [
                ft.Container(
                    height=HOUR_HEIGHT,
                    border=ft.border.only(top=ft.BorderSide(1, theme.NEUTRAL_900)),
                )
                for _ in range(self.day_start, self.day_end)
            ],
            spacing=0,
            tight=True,
        )
        layers: list[ft.Control] = [lines] + self._blocks(by_day.get(day, []))
        if is_today:
            now_line = self._now_line()
            if now_line is not None:
                layers.append(now_line)

        return ft.Container(
            ft.Column(
                [header, ft.Container(ft.Stack(layers), height=body_height)],
                spacing=0,
                tight=True,
            ),
            expand=True,
            bgcolor=theme.ACCENT_900 if is_today else None,
            border=ft.border.only(left=ft.BorderSide(1, theme.NEUTRAL_900)),
        )

    def _blocks(self, items: list[Item]) -> list[ft.Control]:
        """The day's blocks, with everything that overlaps sharing the width."""
        placed = []
        for item in items:
            offset = self._offset_for(item.due_at)
            if offset is None:
                continue  # outside the drawn window
            height = max(MIN_BLOCK_HEIGHT, HOUR_HEIGHT * _minutes_of(item) / 60 - 4)
            placed.append((item, offset, height))

        controls: list[ft.Control] = []
        for cluster in _clusters(placed):
            if len(cluster) == 1:
                item, top, height = cluster[0]
                controls.append(self._block(item, top, height))
                continue
            lanes = _lanes(cluster)
            top = min(entry[1] for entry in cluster)
            bottom = max(entry[1] + entry[2] for entry in cluster)
            controls.append(
                ft.Container(
                    ft.Row(
                        [
                            ft.Container(
                                ft.Stack(
                                    [
                                        # Positioned inside the cluster, so the
                                        # lane knows nothing about the day.
                                        self._block(
                                            item, offset - top, height, inset=0, compact=True
                                        )
                                        for item, offset, height in lane
                                    ]
                                ),
                                expand=True,
                            )
                            for lane in lanes
                        ],
                        spacing=LANE_GAP,
                        expand=True,
                    ),
                    top=top,
                    left=BLOCK_INSET,
                    right=BLOCK_INSET,
                    height=bottom - top,
                )
            )
        return controls

    def _block(
        self,
        item: Item,
        offset: float,
        height: float,
        inset: int = BLOCK_INSET,
        compact: bool = False,
    ) -> ft.Control:
        # A block sharing its hour is half a column wide or less, so it shows
        # the start only — "09:00–11:00" would wrap over three lines and push
        # the title out of its own block.
        label = item.due_at.strftime("%H:%M")
        if item.end_at is not None and not compact:
            label += f"–{item.end_at.strftime('%H:%M')}"
        return ft.Container(
            ft.Column(
                [
                    ft.Text(
                        label,
                        max_lines=1,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        style=ft.TextStyle(size=theme.SIZE_META, color=theme.ACCENT_200),
                    ),
                    ft.Text(
                        item.title,
                        max_lines=2,
                        overflow=ft.TextOverflow.ELLIPSIS,
                        style=ft.TextStyle(size=theme.SIZE_SMALL, color=theme.TEXT),
                    ),
                ],
                spacing=0,
                tight=True,
            ),
            top=offset,
            left=inset,
            right=inset,
            height=height,
            # A shared lane can be too narrow for the title; hovering says what
            # the block is without opening it.
            tooltip=f"{label} · {item.title}",
            bgcolor=theme.ACCENT_800,
            border=ft.border.only(left=ft.BorderSide(2, theme.ACCENT_500)),
            border_radius=theme.RADIUS_SM,
            padding=ft.padding.symmetric(theme.SPACE_1, theme.SPACE_2),
            on_click=lambda e, i=item.id: self._edit(i),
            ink=False,
        )

    def _now_line(self) -> ft.Control | None:
        offset = self._offset_for(datetime.now())
        if offset is None:
            return None
        return ft.Container(
            ft.Row(
                [
                    ft.Container(width=7, height=7, bgcolor=theme.ACCENT, border_radius=999),
                    ft.Container(height=1, bgcolor=theme.ACCENT, expand=True),
                ],
                spacing=0,
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
            top=offset,
            left=0,
            right=0,
            height=7,
        )

    def _offset_for(self, moment: datetime) -> float | None:
        """Vertical position of a time inside the drawn day, or None if outside."""
        minutes = (moment.hour - self.day_start) * 60 + moment.minute
        if minutes < 0 or moment.hour >= self.day_end:
            return None
        return minutes / 60 * HOUR_HEIGHT

    def _edit(self, item_id: int) -> None:
        item = items_service.get(item_id)
        if item is not None:
            ItemDialog(self.page, on_saved=self.refresh, item=item).open()


def _monday_of(day: date) -> date:
    return day - timedelta(days=day.weekday())


# Both take and return "placed" entries — (item, top, height) triples. Only the
# geometry is read, so they are testable without a page or a database.


def _clusters(placed: list[tuple]) -> list[list[tuple]]:
    """Split a day into runs of blocks that overlap on screen.

    A cluster grows as long as the next block starts before the furthest end
    reached so far — 9:00–11:00 and 10:00–10:30 and 10:15–12:00 are one
    cluster of three, even though the first and the third never meet directly.
    """
    clusters: list[list[tuple]] = []
    for entry in sorted(placed, key=lambda e: (e[1], -e[2])):
        if clusters and entry[1] < max(e[1] + e[2] for e in clusters[-1]):
            clusters[-1].append(entry)
        else:
            clusters.append([entry])
    return clusters


def _lanes(cluster: list[tuple]) -> list[list[tuple]]:
    """Deal a cluster into lanes: each block goes into the first lane whose
    last block has already ended, so a cluster uses as few lanes as it can."""
    lanes: list[list[tuple]] = []
    for entry in cluster:
        for lane in lanes:
            last = lane[-1]
            if last[1] + last[2] <= entry[1]:
                lane.append(entry)
                break
        else:
            lanes.append([entry])
    return lanes


def _minutes_of(item: Item) -> int:
    """How long a block runs — its real span, or the fallback length."""
    if item.end_at is None or item.due_at is None or item.end_at <= item.due_at:
        return DEFAULT_MINUTES
    return int((item.end_at - item.due_at).total_seconds() // 60)


def _window_for(items: list[Item]) -> tuple[int, int]:
    """The hour range to draw: the working day, widened by anything outside it —
    by an appointment's end as well as its start, so nothing is cut off."""
    starts = [i.due_at.hour for i in items if i.due_at is not None]
    ends = []
    for i in items:
        if i.due_at is None:
            continue
        finish = i.due_at + timedelta(minutes=_minutes_of(i))
        # An entry running past midnight is clamped; the grid draws one day.
        ends.append(24 if finish.date() > i.due_at.date() else finish.hour + 1)
    start = min([DEFAULT_START] + starts)
    end = max([DEFAULT_END] + ends)
    return start, min(end, 24)
