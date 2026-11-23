"""FastMCP server exposing GUPPI query and write tools (no delete)."""
import sys
from functools import wraps

from mcp.server.fastmcp import FastMCP

from . import items
from .client import GuppiClient, GuppiError
from .config import load_config

WRITE = "[SCHREIBT] "

FIELDS_DOC = (
    "Typen: TASK, IDEA, GOAL, APPOINTMENT, SHOPPING_ITEM, NOTE. Datum als ISO, z. B. 2026-11-20 oder "
    "2026-11-20T14:30 (lokale Zeit). priority: LOW, MEDIUM, HIGH. category: nur Namen aus guppi_categories "
    "(für Termine und Einkäufe frei). recurrence nur für Termine (RRULE, z. B. FREQ=WEEKLY)."
)


def _friendly(fn):
    """Errors come back as text, so the model can read and react instead of failing the call."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (GuppiError, ValueError) as e:
            return f"Fehler: {e}"
    return wrapper


def build_server(client: GuppiClient) -> FastMCP:
    mcp = FastMCP("guppi")

    # ---- read ----
    @mcp.tool()
    @_friendly
    def guppi_search(query: str, status: str = "open") -> str:
        """Alle GUPPI-Einträge (Aufgaben, Ideen, Ziele, Termine, Einkäufe, Wiki) per Volltext durchsuchen.
        status: open, done oder archived."""
        return items.search(client, query, status)

    @mcp.tool()
    @_friendly
    def guppi_list(type: str = "TASK", filter: str = "open", query: str = "") -> str:
        """Einträge eines Typs auflisten (TASK, IDEA, GOAL, APPOINTMENT, SHOPPING_ITEM, NOTE).
        filter: open, today, done, all; query filtert zusätzlich nach Text."""
        return items.list_items(client, type, filter, query)

    @mcp.tool()
    @_friendly
    def guppi_get(item_id: int) -> str:
        """Einen GUPPI-Eintrag mit allen Feldern und vollständigen Notizen lesen."""
        return items.get_item(client, item_id)

    @mcp.tool()
    @_friendly
    def guppi_today() -> str:
        """Tagesübersicht: heutige Termine, fällige/überfällige Aufgaben, heute angelegt und erledigt."""
        return items.today(client)

    @mcp.tool()
    @_friendly
    def guppi_appointments(start: str, end: str) -> str:
        """Termine (inkl. Serienterminen) zwischen start und end (ISO, z. B. 2026-11-16 bis 2026-11-23)."""
        return items.appointments(client, start, end)

    @mcp.tool()
    @_friendly
    def guppi_focus() -> str:
        """Woran der Nutzer gerade arbeitet: die aktivsten Themen (Tags) der letzten 14 Tage mit Trend, Zahlen und
        Nachbarthemen, dazu eingeschlafene Themen mit offenen Einträgen. Von GUPPI exakt gezählt, kein Modell."""
        return items.focus(client)

    @mcp.tool()
    @_friendly
    def guppi_category(category: str, filter: str = "open") -> str:
        """Alle Einträge einer Kategorie, alle Typen in einer Antwort, mit Notizanfang.
        filter: open, today, done, all."""
        return items.category(client, category, filter)

    @mcp.tool()
    @_friendly
    def guppi_recall(text: str = "") -> str:
        """Was wartet auf diesen Anlass? Offene Erinnerungen („Wenn ich X sehe/anfasse, …“), deren Anlass der
        Text nennt – z. B. ein Name, ein Ort oder eine Datei, bevor man sie bearbeitet. Ohne Text: alle."""
        return items.recall(client, text)

    @mcp.tool()
    @_friendly
    def guppi_categories() -> str:
        """Die Kategorienliste für Aufgaben, Ideen, Ziele und Wiki-Einträge."""
        return items.categories(client)

    # ---- write ----
    @mcp.tool(description=WRITE + "Neuen GUPPI-Eintrag anlegen. " + FIELDS_DOC)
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
        + "GUPPI-Eintrag ändern. Nur angegebene Felder werden geändert; ein leerer String entfernt den Wert "
        "(z. B. due_at=\"\"). tags ersetzt alle Tags. notes ersetzt die ganzen Notizen – vorher guppi_get. "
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

    @mcp.tool(description=WRITE + "Eintrag als erledigt markieren (done=false öffnet ihn wieder).")
    @_friendly
    def guppi_set_done(item_id: int, done: bool = True) -> str:
        return items.set_done(client, item_id, done)

    @mcp.tool(description=WRITE + "Eintrag archivieren (ausblenden, nicht löschen; rückgängig mit guppi_restore).")
    @_friendly
    def guppi_archive(item_id: int) -> str:
        return items.archive(client, item_id)

    @mcp.tool(description=WRITE + "Archivierten Eintrag wiederherstellen.")
    @_friendly
    def guppi_restore(item_id: int) -> str:
        return items.restore(client, item_id)

    @mcp.tool(description=WRITE + "Neue Kategorie zur Kategorienliste hinzufügen.")
    @_friendly
    def guppi_add_category(name: str) -> str:
        return items.add_category(client, name)

    @mcp.tool(
        description=WRITE
        + "Freitext an GUPPIs Erfassung übergeben, wie eine Chat-Eingabe in der App. GUPPIs lokales Modell "
        "zerlegt ihn im Hintergrund in Einträge. Für genau definierte Einträge besser guppi_create. "
        "wait=true wartet (bis 3 Minuten) und nennt, was angelegt wurde."
    )
    @_friendly
    def guppi_capture(text: str, wait: bool = False) -> str:
        return items.capture(client, text, wait)

    return mcp


def main() -> None:
    config = load_config()
    print(f"guppi-mcp: GUPPI-API unter {config.base_url}", file=sys.stderr)
    build_server(GuppiClient(config)).run()


if __name__ == "__main__":
    main()
