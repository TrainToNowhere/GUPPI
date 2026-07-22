"""Create/edit modal for items — the terminal counterpart of ui/item_dialog.py.

Same rules as the GUI dialog: the type cannot be changed on an existing item,
the title is required, and a recurrence without a due date is refused (the
roller in services/recurrence.py rolls off the due date, so it would silently
never recur).
"""

from __future__ import annotations

from datetime import datetime

from textual.app import ComposeResult
from textual.containers import Horizontal, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Footer, Input, Label, Select, Static, TextArea

from workplanner.db.models import Item, ItemType, Priority
from workplanner.i18n import t
from workplanner.services import items as items_service
from workplanner.tui.dateinput import DueFormatError, format_due_input, parse_due

# Same mapping as the GUI dialog: readable choice -> rule the roller understands.
RECURRENCE_OPTIONS = [
    ("", "item.recurrence.none"),
    ("daily:1", "item.recurrence.daily"),
    ("weekly:1", "item.recurrence.weekly"),
    ("weekly:2", "item.recurrence.weekly2"),
    ("weekly:4", "item.recurrence.weekly4"),
    ("monthly_date", "item.recurrence.monthly_date"),
    ("monthly_weekday", "item.recurrence.monthly_weekday"),
]

NO_VALUE = "—"  # Select needs a real value; empty string is not allowed as one


class ItemDialog(ModalScreen[bool]):
    """Dismisses with True when something was saved, False otherwise."""

    BINDINGS = [
        ("escape", "cancel", t("action.cancel")),
        ("ctrl+s", "save", t("action.save")),
    ]

    def __init__(self, item: Item | None = None, default_type: ItemType = ItemType.TASK,
                 default_due: datetime | None = None) -> None:
        super().__init__()
        self.item = item
        self.default_type = default_type
        self.default_due = default_due

    def compose(self) -> ComposeResult:
        item = self.item
        with VerticalScroll(id="dialog"):
            yield Label(t("item.edit") if item else t("item.new"), classes="section")

            yield Label(t("item.type"))
            yield Select(
                [(t(f"item.type.{it.value}"), it.value) for it in ItemType],
                value=(item.type if item else self.default_type).value,
                allow_blank=False,
                disabled=item is not None,  # changing the type of an existing item is not supported
                id="type",
            )

            yield Label(t("item.title"))
            yield Input(value=item.title if item else "", id="title")

            yield Label(t("item.notes"))
            yield TextArea(item.notes or "" if item else "", id="notes")

            yield Label(t("item.category"))
            yield Input(value=(item.category or "") if item else "", id="category")

            yield Label(t("item.tags"))
            yield Input(value=", ".join(item.tags) if item else "", id="tags")

            yield Label(t("item.due"))
            yield Input(
                value=format_due_input(item.due_at if item else self.default_due),
                placeholder=t("item.due.hint"),
                id="due",
            )

            yield Label(t("item.priority"))
            yield Select(
                [(t("item.priority.none"), NO_VALUE)] + [(t(f"item.priority.{p.value}"), p.value) for p in Priority],
                value=item.priority.value if item and item.priority else NO_VALUE,
                allow_blank=False,
                id="priority",
            )

            yield Label(t("item.recurrence"))
            yield Select(self._recurrence_options(), value=self._current_recurrence(), allow_blank=False,
                         id="recurrence")

            if item is not None:
                yield Label(t("item.links"), classes="section")
                yield Static(self._links_text(item.id), id="links")

            yield Static("", id="dialog-error", classes="error hidden")
            with Horizontal(id="dialog-actions"):
                yield Button(t("action.save"), variant="primary", id="save")
                yield Button(t("action.cancel"), id="cancel")
        # The base screen's footer is covered by the modal, so it carries its own.
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#title", Input).focus()

    # --- helpers -----------------------------------------------------------

    def _current_recurrence(self) -> str:
        return (self.item.recurrence or NO_VALUE) if self.item and self.item.recurrence else NO_VALUE

    def _recurrence_options(self) -> list[tuple[str, str]]:
        options = [(t(key), value or NO_VALUE) for value, key in RECURRENCE_OPTIONS]
        current = self._current_recurrence()
        if current != NO_VALUE and current not in {value for _, value in options}:
            # Keep an unusual stored rule (e.g. weekly:3 from the LLM) selectable.
            options.append((current, current))
        return options

    def _links_text(self, item_id: int) -> str:
        links = items_service.links_for(item_id)
        if not links:
            return f"[dim]{t('item.links.empty')}[/dim]"
        return "\n".join(f"• {other.title} ({link.relation.value})" for link, other in links)

    def _fail(self, message: str, focus: str) -> None:
        error = self.query_one("#dialog-error", Static)
        error.update(message)
        error.remove_class("hidden")
        self.query_one(focus).focus()

    @staticmethod
    def _select_value(select: Select) -> str | None:
        value = select.value
        return None if value in (NO_VALUE, Select.BLANK) else str(value)

    # --- actions -----------------------------------------------------------

    def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "save":
            self.action_save()
        else:
            self.action_cancel()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.action_save()

    def action_cancel(self) -> None:
        self.dismiss(False)

    def action_save(self) -> None:
        title = self.query_one("#title", Input).value.strip()
        if not title:
            self._fail(t("item.title.required"), "#title")
            return

        try:
            due_at = parse_due(self.query_one("#due", Input).value)
        except DueFormatError as error:
            self._fail(str(error), "#due")
            return

        recurrence = self._select_value(self.query_one("#recurrence", Select))
        if recurrence and due_at is None:
            self._fail(t("item.recurrence.requires_due"), "#due")
            return

        priority = self._select_value(self.query_one("#priority", Select))
        fields = dict(
            title=title,
            notes=self.query_one("#notes", TextArea).text.strip() or None,
            category=self.query_one("#category", Input).value.strip() or None,
            tags=[part.strip() for part in self.query_one("#tags", Input).value.split(",") if part.strip()],
            due_at=due_at,
            priority=Priority(priority) if priority else None,
            recurrence=recurrence,
        )
        if self.item is None:
            items_service.create(type=ItemType(str(self.query_one("#type", Select).value)), **fields)
        else:
            items_service.update(self.item.id, **fields)

        self.app.notify(t("item.saved"))
        self.dismiss(True)
