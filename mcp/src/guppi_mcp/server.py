"""FastMCP server exposing GUPPI query and write tools (no delete)."""
import sys
from functools import wraps

from mcp.server.fastmcp import FastMCP

from . import items
from .client import GuppiClient, GuppiError
from .config import load_config

WRITE = "[WRITE] "

FIELDS_DOC = (
    "Types: TASK, IDEA, GOAL, APPOINTMENT, SHOPPING_ITEM, NOTE. Date as ISO, e.g. 2026-11-20 or "
    "2026-11-20T14:30 (local time). priority: LOW, MEDIUM, HIGH. category: only names from guppi_categories "
    "(appointments from its appointment list; free for shopping). recurrence only for appointments: daily:N, weekly:N, monthly_date, "
    "monthly_weekday, yearly (N = interval; the due date sets the weekday/day); a plain RRULE "
    "(FREQ=DAILY/WEEKLY/MONTHLY/YEARLY, INTERVAL, monthly BYDAY=2TU) is translated, anything else is refused."
)


def _friendly(fn):
    """Errors come back as text, so the model can read and react instead of failing the call."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (GuppiError, ValueError) as e:
            return f"Error: {e}"
    return wrapper


def build_server(client: GuppiClient) -> FastMCP:
    mcp = FastMCP("guppi")

    # ---- read ----
    @mcp.tool()
    @_friendly
    def guppi_search(query: str, status: str = "open") -> str:
        """Search all GUPPI entries (tasks, ideas, goals, appointments, shopping, wiki) by full text.
        status: open, done, or archived."""
        return items.search(client, query, status)

    @mcp.tool()
    @_friendly
    def guppi_list(type: str = "TASK", filter: str = "open", query: str = "") -> str:
        """List entries of a type (TASK, IDEA, GOAL, APPOINTMENT, SHOPPING_ITEM, NOTE).
        filter: open, today, done, all; query additionally filters by text."""
        return items.list_items(client, type, filter, query)

    @mcp.tool()
    @_friendly
    def guppi_get(item_id: int) -> str:
        """Read one GUPPI entry with all fields and full notes."""
        return items.get_item(client, item_id)

    @mcp.tool()
    @_friendly
    def guppi_today() -> str:
        """Daily overview: today's appointments, due/overdue tasks, created and done today."""
        return items.today(client)

    @mcp.tool()
    @_friendly
    def guppi_appointments(start: str, end: str) -> str:
        """Appointments (including recurring) between start and end (ISO, e.g. 2026-11-16 to 2026-11-23)."""
        return items.appointments(client, start, end)

    @mcp.tool()
    @_friendly
    def guppi_focus() -> str:
        """What the user is working on: the most active topics (tags) from the last 14 days with trend, numbers and
        neighboring topics, plus dormant topics with open entries. Counted exactly by GUPPI, no model."""
        return items.focus(client)

    @mcp.tool()
    @_friendly
    def guppi_category(category: str, filter: str = "open") -> str:
        """All entries of one category, all types in one answer, with notes preview.
        filter: open, today, done, all."""
        return items.category(client, category, filter)

    @mcp.tool()
    @_friendly
    def guppi_recall(text: str = "") -> str:
        """What is waiting for this cue? Open reminders ("When I see/touch X, …"), whose cue the
        text names – e.g. a name, a place, or a file before you edit it. Without text: all."""
        return items.recall(client, text)

    @mcp.tool()
    @_friendly
    def guppi_categories() -> str:
        """The categories list for tasks, ideas, goals, and wiki entries, then the list for appointments."""
        return items.categories(client)

    # ---- write ----
    @mcp.tool(description=WRITE + "Create a new GUPPI entry. " + FIELDS_DOC)
    @_friendly
    def guppi_create(
        type: str,
        title: str,
        notes: str | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        due_at: str | None = None,
        end_at: str | None = None,
        priority: str | None = None,
        recurrence: str | None = None,
    ) -> str:
        return items.create_item(
            client, type, title, notes=notes, category=category, tags=tags, due_at=due_at, end_at=end_at,
            priority=priority, recurrence=recurrence,
        )

    @mcp.tool(
        description=WRITE
        + "Modify a GUPPI entry. Only specified fields are changed; an empty string removes the value "
        "(e.g. due_at=\"\"). tags replaces all tags. notes replaces all notes – use guppi_get first. "
        + FIELDS_DOC
    )
    @_friendly
    def guppi_update(
        item_id: int,
        type: str | None = None,
        title: str | None = None,
        notes: str | None = None,
        category: str | None = None,
        tags: list[str] | None = None,
        due_at: str | None = None,
        end_at: str | None = None,
        priority: str | None = None,
        recurrence: str | None = None,
    ) -> str:
        return items.update_item(
            client, item_id, type=type, title=title, notes=notes, category=category, tags=tags, due_at=due_at,
            end_at=end_at, priority=priority, recurrence=recurrence,
        )

    @mcp.tool(description=WRITE + "Mark entry as done (done=false reopens it).")
    @_friendly
    def guppi_set_done(item_id: int, done: bool = True) -> str:
        return items.set_done(client, item_id, done)

    @mcp.tool(description=WRITE + "Archive entry (hide, not delete; undo with guppi_restore).")
    @_friendly
    def guppi_archive(item_id: int) -> str:
        return items.archive(client, item_id)

    @mcp.tool(description=WRITE + "Restore archived entry.")
    @_friendly
    def guppi_restore(item_id: int) -> str:
        return items.restore(client, item_id)

    @mcp.tool(description=WRITE + "Add new category to the categories list; appointment=true adds it to the "
              "appointments' list instead.")
    @_friendly
    def guppi_add_category(name: str, appointment: bool = False) -> str:
        return items.add_category(client, name, appointment)

    @mcp.tool(
        description=WRITE
        + "Pass free text to GUPPI's capture, like a chat input in the app. GUPPI's local model "
        "breaks it down into entries in the background. For precisely defined entries, use guppi_create instead. "
        "wait=true waits (up to 3 minutes) and reports what was created."
    )
    @_friendly
    def guppi_capture(text: str, wait: bool = False) -> str:
        return items.capture(client, text, wait)

    return mcp


def main() -> None:
    config = load_config()
    print(f"guppi-mcp: GUPPI API at {config.base_url}", file=sys.stderr)
    build_server(GuppiClient(config)).run()


if __name__ == "__main__":
    main()
