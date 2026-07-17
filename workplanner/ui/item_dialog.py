"""Create/edit dialog for items, with date/time pickers and link list."""

from __future__ import annotations

from datetime import datetime, time
from typing import Callable

import flet as ft

from workplanner.db.models import Item, ItemType, Priority
from workplanner.i18n import get_language, t
from workplanner.services import items as items_service
from workplanner.ui.format import format_due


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

        self.type_dd = ft.Dropdown(
            label=t("item.type"),
            value=(item.type if item else default_type).value,
            options=[ft.dropdown.Option(it.value, t(f"item.type.{it.value}")) for it in ItemType],
            disabled=item is not None,
        )
        self.title_tf = ft.TextField(label=t("item.title"), value=item.title if item else "", autofocus=True)
        self.notes_tf = ft.TextField(
            label=t("item.notes"), value=(item.notes or "") if item else "", multiline=True, min_lines=2, max_lines=6
        )
        self.category_tf = ft.TextField(label=t("item.category"), value=(item.category or "") if item else "")
        self.tags_tf = ft.TextField(label=t("item.tags"), value=", ".join(item.tags) if item else "")
        self.priority_dd = ft.Dropdown(
            label=t("item.priority"),
            value=item.priority.value if item and item.priority else "",
            options=[ft.dropdown.Option("", t("item.priority.none"))]
            + [ft.dropdown.Option(p.value, t(f"item.priority.{p.value}")) for p in Priority],
        )
        self.recurrence_tf = ft.TextField(
            label=t("item.recurrence"),
            value=(item.recurrence or "") if item else "",
            hint_text=t("item.recurrence.hint"),
        )
        self.due_text = ft.Text(self._due_display())

        due_row = ft.Row(
            [
                ft.OutlinedButton(t("item.due"), icon=ft.Icons.CALENDAR_MONTH, on_click=self._pick_date),
                ft.IconButton(ft.Icons.CLEAR, tooltip=t("item.due.clear"), on_click=self._clear_due),
                self.due_text,
            ],
            wrap=True,
        )

        controls: list[ft.Control] = [
            self.type_dd,
            self.title_tf,
            self.notes_tf,
            self.category_tf,
            self.tags_tf,
            due_row,
            self.priority_dd,
            self.recurrence_tf,
        ]
        if item is not None:
            controls.append(self._links_section(item.id))

        self.dialog = ft.AlertDialog(
            modal=True,
            title=ft.Text(t("item.edit") if item else t("item.new")),
            content=ft.Container(
                content=ft.Column(controls, tight=True, scroll=ft.ScrollMode.AUTO),
                width=480,
            ),
            actions=[
                ft.TextButton(t("action.cancel"), on_click=lambda e: self.page.close(self.dialog)),
                ft.FilledButton(t("action.save"), on_click=self._save),
            ],
        )

    def open(self) -> None:
        self.page.open(self.dialog)

    def _due_display(self) -> str:
        return format_due(self.due_at, get_language()) or t("item.due.none")

    def _links_section(self, item_id: int) -> ft.Control:
        links = items_service.links_for(item_id)
        if not links:
            body: list[ft.Control] = [ft.Text(t("item.links.empty"), italic=True)]
        else:
            body = [
                ft.Text(f"• {other.title} ({link.relation.value})", size=13)
                for link, other in links
            ]
        return ft.Column([ft.Text(t("item.links"), weight=ft.FontWeight.BOLD)] + body, tight=True)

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
        self.due_text.value = self._due_display()
        self.due_text.update()

    def _save(self, e: ft.ControlEvent) -> None:
        title = (self.title_tf.value or "").strip()
        if not title:
            self.title_tf.error_text = t("item.title.required")
            self.title_tf.update()
            return

        tags = [part.strip() for part in (self.tags_tf.value or "").split(",") if part.strip()]
        fields = dict(
            title=title,
            notes=(self.notes_tf.value or "").strip() or None,
            category=(self.category_tf.value or "").strip() or None,
            tags=tags,
            due_at=self.due_at,
            priority=Priority(self.priority_dd.value) if self.priority_dd.value else None,
            recurrence=(self.recurrence_tf.value or "").strip() or None,
        )
        if self.item is None:
            items_service.create(type=ItemType(self.type_dd.value), **fields)
        else:
            items_service.update(self.item.id, **fields)

        self.page.close(self.dialog)
        self.page.open(ft.SnackBar(ft.Text(t("item.saved"))))
        self.on_saved()
