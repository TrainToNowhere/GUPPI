"""Create/edit dialog for items, with date/time pickers and link list."""

from __future__ import annotations

from datetime import datetime, time, timedelta
from typing import Callable

import flet as ft

from mindunload.db.models import Item, ItemType, Priority
from mindunload.i18n import get_language, t
from mindunload.services import items as items_service
from mindunload.ui import theme
from mindunload.ui.format import format_due

# Human-readable recurrence choices mapped to the rules the roller understands
# (services/recurrence.py). Empty value = no recurrence.
RECURRENCE_OPTIONS = [
    ("", "item.recurrence.none"),
    ("daily:1", "item.recurrence.daily"),
    ("weekly:1", "item.recurrence.weekly"),
    ("weekly:2", "item.recurrence.weekly2"),
    ("weekly:4", "item.recurrence.weekly4"),
    ("monthly_date", "item.recurrence.monthly_date"),
    ("monthly_weekday", "item.recurrence.monthly_weekday"),
]

# Dropdowns ignore the Column's cross-axis stretch in flet 0.28 and shrink to
# their longest option, so the form width is handed to them explicitly.
FORM_WIDTH = 440


class ItemDialog:
    """One instance per open dialog. on_saved is called after commit."""

    def __init__(
        self,
        page: ft.Page,
        on_saved: Callable[[], None],
        item: Item | None = None,
        default_type: ItemType = ItemType.TASK,
    ):
        self.page = page
        self.on_saved = on_saved
        self.item = item
        self.due_at: datetime | None = item.due_at if item else None
        self.end_at: datetime | None = item.end_at if item else None

        self.type_dd = theme.dropdown(
            label=t("item.type"),
            width=FORM_WIDTH,
            value=(item.type if item else default_type).value,
            options=[ft.dropdown.Option(it.value, t(f"item.type.{it.value}")) for it in ItemType],
            disabled=item is not None,
        )
        self.title_tf = theme.text_field(label=t("item.title"), value=item.title if item else "", autofocus=True)
        self.notes_tf = theme.text_field(
            label=t("item.notes"), value=(item.notes or "") if item else "", multiline=True, min_lines=2, max_lines=6
        )
        self.category_tf = theme.text_field(label=t("item.category"), value=(item.category or "") if item else "")
        self.tags_tf = theme.text_field(label=t("item.tags"), value=", ".join(item.tags) if item else "")
        self.priority_dd = theme.dropdown(
            label=t("item.priority"),
            width=FORM_WIDTH,
            value=item.priority.value if item and item.priority else "",
            options=[ft.dropdown.Option("", t("item.priority.none"))]
            + [ft.dropdown.Option(p.value, t(f"item.priority.{p.value}")) for p in Priority],
        )
        current_recurrence = (item.recurrence or "") if item else ""
        recurrence_options = [ft.dropdown.Option(value, t(key)) for value, key in RECURRENCE_OPTIONS]
        if current_recurrence and current_recurrence not in {value for value, _ in RECURRENCE_OPTIONS}:
            # Keep an unusual stored rule (e.g. weekly:3 from the LLM) selectable.
            recurrence_options.append(ft.dropdown.Option(current_recurrence, current_recurrence))
        self.recurrence_dd = theme.dropdown(
            label=t("item.recurrence"),
            width=FORM_WIDTH,
            value=current_recurrence,
            options=recurrence_options,
        )
        self.due_text = theme.muted(self._due_display())
        self.end_text = theme.muted(self._end_display())

        due_row = ft.Row(
            [
                theme.secondary_button(t("item.due"), icon=ft.Icons.CALENDAR_MONTH, on_click=self._pick_date),
                ft.IconButton(
                    ft.Icons.CLEAR,
                    icon_size=18,
                    icon_color=theme.NEUTRAL_500,
                    tooltip=t("item.due.clear"),
                    on_click=self._clear_due,
                ),
                self.due_text,
            ],
            spacing=theme.SPACE_2,
            wrap=True,
        )
        # Only an appointment runs for a while; a task has a moment, not a span.
        self.end_row = ft.Row(
            [
                theme.secondary_button(
                    t("item.end"), icon=ft.Icons.SCHEDULE, on_click=self._pick_end
                ),
                ft.IconButton(
                    ft.Icons.CLEAR,
                    icon_size=18,
                    icon_color=theme.NEUTRAL_500,
                    tooltip=t("item.end.clear"),
                    on_click=self._clear_end,
                ),
                self.end_text,
            ],
            spacing=theme.SPACE_2,
            wrap=True,
            visible=self._is_appointment(),
        )
        self.type_dd.on_change = self._type_changed

        controls: list[ft.Control] = [
            self.type_dd,
            self.title_tf,
            self.notes_tf,
            self.category_tf,
            self.tags_tf,
            due_row,
            self.end_row,
            self.priority_dd,
            self.recurrence_dd,
        ]
        if item is not None:
            controls.append(self._links_section(item.id))

        self.dialog = ft.AlertDialog(
            modal=True,
            bgcolor=theme.SURFACE,
            surface_tint_color=ft.Colors.TRANSPARENT,
            elevation=0,
            shape=ft.RoundedRectangleBorder(radius=theme.RADIUS_LG),
            title=theme.heading(t("item.edit") if item else t("item.new")),
            content=ft.Container(
                content=ft.Column(
                    controls,
                    tight=True,
                    spacing=theme.SPACE_4,
                    scroll=ft.ScrollMode.AUTO,
                ),
                width=FORM_WIDTH,
            ),
            actions=[
                # An existing entry can be deleted from where it is open. The
                # week grid has no room for a control on a block — an
                # appointment at 9:00 next to one at 9:15 is half a column wide
                # — so the dialog it opens carries the action, the way the row
                # in ui/views/items_list.py carries it there. Deleting means
                # archiving (services/items.py), so it is not the destructive
                # button it reads as; it sits left of Cancel/Save all the same.
                *(
                    [
                        theme.ghost_button(
                            t("item.archive"),
                            icon=ft.Icons.ARCHIVE_OUTLINED,
                            on_click=self._archive,
                        ),
                        ft.Container(expand=True),
                    ]
                    if item is not None
                    else []
                ),
                theme.ghost_button(t("action.cancel"), on_click=lambda e: self.page.close(self.dialog)),
                theme.primary_button(t("action.save"), on_click=self._save),
            ],
            actions_padding=ft.padding.only(theme.SPACE_4, 0, theme.SPACE_4, theme.SPACE_4),
        )

    def open(self) -> None:
        self.page.open(self.dialog)

    def _due_display(self) -> str:
        return format_due(self.due_at, get_language()) or t("item.due.none")

    def _end_display(self) -> str:
        if self.end_at is None:
            return t("item.end.none")
        if self.due_at is not None and self.end_at.date() == self.due_at.date():
            return self.end_at.strftime("%H:%M")  # same day: the time is enough
        return format_due(self.end_at, get_language())

    def _is_appointment(self) -> bool:
        return self.type_dd.value == ItemType.APPOINTMENT.value

    def _type_changed(self, e: ft.ControlEvent) -> None:
        self.end_row.visible = self._is_appointment()
        self.end_row.update()

    # --- end of an appointment -------------------------------------------

    def _pick_end(self, e: ft.ControlEvent) -> None:
        if self.due_at is None:
            self.page.open(ft.SnackBar(ft.Text(t("item.end.needs_due"))))
            return
        default = self.end_at.time() if self.end_at else (self.due_at + timedelta(hours=1)).time()
        self.page.open(ft.TimePicker(value=default, on_change=self._end_chosen))

    def _end_chosen(self, e: ft.ControlEvent) -> None:
        if e.control.value is None or self.due_at is None:
            return
        end = datetime.combine(self.due_at.date(), e.control.value)
        # A span that ends before it starts is a next-day end, not an error.
        if end <= self.due_at:
            end += timedelta(days=1)
        self.end_at = end
        self.end_text.value = self._end_display()
        self.end_text.update()

    def _clear_end(self, e: ft.ControlEvent) -> None:
        self.end_at = None
        self.end_text.value = self._end_display()
        self.end_text.update()

    def _links_section(self, item_id: int) -> ft.Control:
        links = items_service.links_for(item_id)
        if not links:
            body: list[ft.Control] = [theme.muted(t("item.links.empty"))]
        else:
            body = [
                ft.Text(f"• {other.title} ({link.relation.value})", size=theme.SIZE_SMALL)
                for link, other in links
            ]
        return ft.Column(
            [theme.section_title(t("item.links"))] + body, tight=True, spacing=theme.SPACE_1
        )

    def _pick_date(self, e: ft.ControlEvent) -> None:
        picker = ft.DatePicker(value=self.due_at, on_change=self._date_chosen)
        self.page.open(picker)

    def _date_chosen(self, e: ft.ControlEvent) -> None:
        if e.control.value is None:
            return
        chosen: datetime = e.control.value
        previous = self.due_at
        self.due_at = datetime.combine(
            chosen.date(), previous.time() if previous else time(0, 0)
        )
        self.due_text.value = self._due_display()
        self.due_text.update()
        # Appointments get a time as well; tasks usually only need the day.
        if self.type_dd.value == ItemType.APPOINTMENT.value:
            time_picker = ft.TimePicker(
                value=previous.time() if previous else time(9, 0), on_change=self._time_chosen
            )
            self.page.open(time_picker)

    def _time_chosen(self, e: ft.ControlEvent) -> None:
        if e.control.value is None or self.due_at is None:
            return
        self.due_at = datetime.combine(self.due_at.date(), e.control.value)
        self.due_text.value = self._due_display()
        self.due_text.update()

    def _clear_due(self, e: ft.ControlEvent) -> None:
        self.due_at = None
        self.end_at = None  # an end without a start is meaningless
        self.due_text.value = self._due_display()
        self.due_text.update()
        self.end_text.value = self._end_display()
        self.end_text.update()

    def _archive(self, e: ft.ControlEvent) -> None:
        if self.item is None:
            return
        items_service.archive(self.item.id)
        self.page.close(self.dialog)
        self.page.open(ft.SnackBar(ft.Text(t("item.archived"))))
        self.on_saved()  # the view behind the dialog has one entry less

    def _save(self, e: ft.ControlEvent) -> None:
        title = (self.title_tf.value or "").strip()
        if not title:
            self.title_tf.error_text = t("item.title.required")
            self.title_tf.update()
            return

        recurrence = (self.recurrence_dd.value or "").strip() or None
        # A recurrence rolls off the due date (services/recurrence.py); without a
        # date it would silently never recur, so require one.
        self.recurrence_dd.error_text = None
        if recurrence and self.due_at is None:
            self.recurrence_dd.error_text = t("item.recurrence.requires_due")
            self.recurrence_dd.update()
            return

        tags = [part.strip() for part in (self.tags_tf.value or "").split(",") if part.strip()]
        fields = dict(
            title=title,
            notes=(self.notes_tf.value or "").strip() or None,
            category=(self.category_tf.value or "").strip() or None,
            tags=tags,
            due_at=self.due_at,
            end_at=self.end_at if self.type_dd.value == ItemType.APPOINTMENT.value else None,
            priority=Priority(self.priority_dd.value) if self.priority_dd.value else None,
            recurrence=recurrence,
        )
        if self.item is None:
            items_service.create(type=ItemType(self.type_dd.value), **fields)
        else:
            items_service.update(self.item.id, **fields)

        self.page.close(self.dialog)
        self.page.open(ft.SnackBar(ft.Text(t("item.saved"))))
        self.on_saved()
