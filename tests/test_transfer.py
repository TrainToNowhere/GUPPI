import json
from datetime import datetime, timedelta

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority
from guppi.services import items as items_service
from guppi.services import transfer


def test_export_includes_the_archive_and_no_links():
    """Linked entries are gone; an export that still carried them would promise
    a relation the app cannot show any more."""
    items_service.create(ItemType.TASK, "Aktiv", tags=["a"], priority=Priority.HIGH)
    gone = items_service.create(ItemType.IDEA, "Archiviert")
    items_service.archive(gone.id)

    data = transfer.export_data()

    assert {i["title"] for i in data["items"]} == {"Aktiv", "Archiviert"}
    archived = next(i for i in data["items"] if i["title"] == "Archiviert")
    assert archived["archived_at"] is not None
    assert "links" not in data


def test_export_import_roundtrip_through_file(tmp_path):
    a = items_service.create(ItemType.TASK, "Erste", due_at=datetime(2026, 8, 10, 9, 0), tags=["x"])
    items_service.create(ItemType.NOTE, "Zweite", notes="Details")
    path = tmp_path / "export.json"
    transfer.export_to_file(path)

    # Into an empty database, as on another device: ids are reassigned.
    with session() as s:
        s.query(Item).delete()
    report = transfer.import_data(json.loads(path.read_text(encoding="utf-8")))

    assert report.items == 2
    copy = items_service.list_active(ItemType.TASK)[0]
    assert copy.due_at == datetime(2026, 8, 10, 9, 0) and copy.tags == ["x"]
    assert copy.sync_id == a.sync_id  # the same entry for the mail sync (E171)


def test_the_same_backup_imported_again_doubles_nothing():
    items_service.create(ItemType.TASK, "Erste")
    data = transfer.export_data()

    report = transfer.import_data(json.loads(json.dumps(data)))

    assert report.items == 0 and report.skipped_existing == 1
    assert [i.title for i in items_service.list_active()] == ["Erste"]


def test_an_imported_entry_is_not_mailed_back_to_where_it_came_from():
    from guppi.services import mail_sync
    from test_mail_sync import configure

    items_service.create(ItemType.TASK, "Vom Desktop")
    data = transfer.export_data()
    with session() as s:
        s.query(Item).delete()
    configure()
    mail_sync.collect_outgoing()  # the sync is set up: from now on a changed entry travels

    transfer.import_data(json.loads(json.dumps(data)))

    assert mail_sync.collect_outgoing().items == []


def test_an_export_without_sync_ids_still_imports_as_new_entries():
    report = transfer.import_data({"items": [{"type": "TASK", "title": "Alt"}, {"type": "TASK", "title": "Älter"}]})

    assert report.items == 2
    ids = {i.sync_id for i in items_service.list_active()}
    assert len(ids) == 2 and None not in ids


def _mindunload(items: dict, research: list | None = None) -> dict:
    """MindUnload's export (2026-12-03): the entries keyed by their id, research answers apart."""
    return {"version": 1, "exportedAt": 1796309132810, "items": items, "researchNotes": research or []}


def _mindunload_item(item_id: int, item_type: str, title: str, **fields) -> dict:
    entry = {"id": item_id, "type": item_type, "title": title, "notes": None, "category": None, "priority": "NONE",
             "dueAt": None, "listName": None, "quantity": None, "tags": [], "done": False, "doneAt": None,
             "createdAt": 1783368028310, "snoozedUntil": None, "archivedAt": None, "researchSuggested": False,
             "recurrence": None}
    entry.update(fields)
    return entry


def test_a_mindunload_export_imports_its_entries_keyed_by_id():
    in_a_week = int((datetime.now() + timedelta(days=7)).timestamp() * 1000)
    report = transfer.import_data(_mindunload({
        "25": _mindunload_item(25, "GOAL", "Planetarium Bochum", category="Freizeit", tags=["kultur"],
                               snoozedUntil=in_a_week),
        "26": _mindunload_item(26, "SHOPPING_ITEM", "Milch", listName="Rewe"),
        "27": _mindunload_item(27, "APPOINTMENT", "Turnen", dueAt=in_a_week, recurrence="weekly"),
    }))

    assert report.items == 3 and report.skipped_invalid == 0
    goal = _only("Planetarium Bochum")
    assert (goal.category, goal.tags, goal.snoozed_until is not None) == ("Freizeit", ["kultur"], True)
    assert _only("Milch").category == "Rewe"
    assert _only("Turnen").recurrence == "weekly"


def _only(title: str) -> Item:
    with session() as s:
        return s.query(Item).filter(Item.title == title).one()


def test_an_entry_already_here_is_not_imported_twice_without_a_sync_id():
    items_service.create(ItemType.NOTE, "Spareschlüssel", notes="Im  Blumentopf\nlinks")
    payload = _mindunload({
        "1": _mindunload_item(1, "NOTE", "spareschlüssel ", notes="Im Blumentopf links"),
        "2": _mindunload_item(2, "NOTE", "Spareschlüssel", notes="Beim Nachbarn"),
    })

    report = transfer.import_data(payload)

    assert (report.items, report.skipped_existing) == (1, 1)
    assert transfer.import_data(payload).items == 0  # a second import adds nothing


def test_a_research_answer_lands_in_the_notes_of_its_entry_once():
    items_service.create(ItemType.IDEA, "Wärmepumpe", notes="Für das Haus")
    payload = _mindunload(
        {"5": _mindunload_item(5, "IDEA", "Wärmepumpe", notes="Für das Haus"),
         "6": _mindunload_item(6, "TASK", "Angebot holen")},
        [{"itemId": 5, "summary": "Luft-Wasser ist am günstigsten.",
          "sources": [{"title": "Ratgeber", "url": "https://example.org/wp"}], "createdAt": 1790000000000},
         {"itemId": 99, "summary": "Zu einem Eintrag, den es nicht mehr gibt.", "sources": [],
          "createdAt": 1790000000000}],
    )

    transfer.import_data(payload)
    transfer.import_data(payload)

    notes = _only("Wärmepumpe").notes
    assert notes.startswith("Für das Haus\n\n## Recherche")
    assert notes.count("Luft-Wasser ist am günstigsten.") == 1
    assert "[Ratgeber](https://example.org/wp)" in notes


def test_android_import_keeps_shopping_items_and_maps_camel_case():
    payload = {
        "items": [
            {
                "id": "1",
                "itemType": "TASK",
                "title": "Ticket anlegen",
                "dueAt": 1786000000000,  # epoch millis, as the Android app exports
                "isDone": False,
                "tags": "jira, backend",
                "createdAt": 1785000000000,
            },
            {
                "id": "2",
                "itemType": "SHOPPING_ITEM",
                "title": "Milch",
                "listName": "Supermarkt",
                "quantity": "2 l",
            },
            {"id": "3", "itemType": "NOTE", "title": "Wissen", "note": "Text"},
            {"id": "4", "itemType": "TASK"},  # no title — unusable
        ],
        "links": [
            {"aId": "1", "bId": "3", "relation": "SAME_TOPIC"},
            {"aId": "1", "bId": "2", "relation": "RELATED"},
        ],
    }

    report = transfer.import_data(payload)

    # The "links" list in the file is ignored: an old export still imports,
    # it just brings no relations with it.
    assert report.items == 3
    assert report.skipped_shopping == 0
    assert report.skipped_invalid == 1  # the untitled task
    titles = {i.title for i in items_service.list_active()}
    assert titles == {"Ticket anlegen", "Wissen", "Milch"}
    task = items_service.list_active(ItemType.TASK)[0]
    assert task.tags == ["jira", "backend"]
    assert task.due_at == datetime.fromtimestamp(1786000000000 / 1000)
    shopping = items_service.list_active(ItemType.SHOPPING_ITEM)[0]
    assert shopping.category == "Supermarkt"
    assert shopping.notes == "2 l"


def test_import_of_unknown_type_is_skipped_not_crashed():
    report = transfer.import_data({"items": [{"type": "RECIPE", "title": "Pasta"}]})
    assert report.items == 0 and report.skipped_invalid == 1
    with session() as s:
        assert s.query(Item).count() == 0


# --- what a backup must bring back (2026-11-27, E108) -------------------------
# The export left out all_day and the mirrors' origin: restored, an all-day entry
# became a midnight appointment, and the 220 calendar/Jira mirrors became own
# entries that the next sync would have created a second time.


def _restore(data: dict) -> None:
    """Into an empty database, as after a reinstall."""
    with session() as s:
        s.query(Item).delete()
    transfer.import_data(json.loads(json.dumps(data)))


def test_an_all_day_entry_comes_back_all_day():
    # Upcoming whatever the day: list_active hides past appointments (a fixed 24.12.2026 expired with it, E152).
    in_a_week = (datetime.now() + timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    item = items_service.create(ItemType.APPOINTMENT, "Urlaub", due_at=in_a_week)
    items_service.update(item.id, all_day=True)

    _restore(transfer.export_data())

    assert items_service.list_active(ItemType.APPOINTMENT)[0].all_day is True


def _tomorrow_at_ten() -> datetime:
    """A mirror that is still upcoming: list_active hides past appointments, and a
    fixed date made these tests expire with the calendar (2026-12-02)."""
    return (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)


def test_a_calendar_mirror_stays_out_of_the_backup():
    """The user, 2026-12-04 (task 1640): the subscribed calendar's appointments do not belong in a backup — the
    subscription brings them back; only appointments made by hand go in."""
    with session() as s:
        s.add(Item(type=ItemType.APPOINTMENT, title="Jour fixe", due_at=_tomorrow_at_ten(),
                   external_source="ics", external_id="uid-1@20261201T100000"))
    items_service.create(ItemType.APPOINTMENT, "Zahnarzt", due_at=_tomorrow_at_ten())

    titles = [entry["title"] for entry in transfer.export_data()["items"]]

    assert titles == ["Zahnarzt"]


def test_a_mirror_in_an_older_backup_is_skipped_when_it_is_here():
    with session() as s:
        s.add(Item(type=ItemType.APPOINTMENT, title="Jour fixe", due_at=_tomorrow_at_ten(),
                   external_source="ics", external_id="uid-1@20261201T100000"))
    older = {"app": "guppi", "version": 1, "items": [
        {"type": "APPOINTMENT", "title": "Jour fixe", "due_at": _tomorrow_at_ten().isoformat(),
         "external_source": "ics", "external_id": "uid-1@20261201T100000"}]}

    report = transfer.import_data(older)

    assert report.items == 0 and report.skipped_existing == 1
    assert len(items_service.list_active(ItemType.APPOINTMENT)) == 1


def test_a_backup_brings_back_the_category_list_and_the_aliases():
    """The user's own structure: 16 categories (Lot, Rezepte, Pläne …) and remembered spellings.
    Restored without them, the editor and the model only knew the defaults."""
    from guppi.services import settings, tag_variants, taxonomy

    taxonomy.add_category("Rezepte")
    tag_variants.remember("kunden", "kunde")
    data = json.loads(json.dumps(transfer.export_data()))
    settings.set("categories", "")
    settings.set("tag_aliases", "{}")

    transfer.import_data(data)

    assert "Rezepte" in taxonomy.categories()
    assert tag_variants.aliases()["kunden"] == "kunde"


def test_a_restore_adds_to_the_list_and_never_overwrites_a_spelling():
    from guppi.services import tag_variants, taxonomy

    tag_variants.remember("meetings", "meeting")
    payload = {"items": [], "settings": {"categories": ["Garten"], "tag_aliases": {"meetings": "besprechung"}}}

    transfer.import_data(payload)

    assert taxonomy.categories()[-1] == "Garten"
    assert tag_variants.aliases()["meetings"] == "meeting"


def test_secrets_never_go_into_a_backup():
    from guppi.services import settings

    settings.set("mail_sync_password", "geheim")

    assert set(transfer.export_data()["settings"]) == {"categories", "tag_aliases"}


def _restore(data: dict) -> None:
    """Into an empty database, as after a lost disk."""
    with session() as s:
        s.query(Item).delete()
    transfer.import_data(json.loads(json.dumps(data)))


def test_a_restore_keeps_the_spelling_of_a_tag():
    """E174: 12 notes from the phone carry tags like "Psychologie"; the restore wrote "psychologie"."""
    items_service.create(ItemType.NOTE, "Lesenotiz", tags=["Psychologie", "KI"])

    _restore(transfer.export_data())

    assert items_service.list_active(ItemType.NOTE)[0].tags == ["Psychologie", "KI"]


def test_a_restore_brings_back_the_summary_of_a_note():
    """E174: 51 summaries were lost by a restore — at four an hour, thirteen hours of the model's time."""
    from guppi.services import summaries

    note = items_service.create(ItemType.NOTE, "Lange Notiz", notes="Satz. " * 200)
    with session() as s:
        row = s.get(Item, note.id)
        row.summary = "Eine Notiz aus vielen gleichen Sätzen."
        row.summary_hash = summaries._hash(row)
        row.summary_at = datetime.now()

    _restore(transfer.export_data())

    back = items_service.list_active(ItemType.NOTE)[0]
    assert back.summary == "Eine Notiz aus vielen gleichen Sätzen."
    assert back.id not in {item.id for item in summaries.pending()}


def test_a_summary_whose_note_changed_is_written_again_after_a_restore():
    from guppi.services import summaries

    data = None
    note = items_service.create(ItemType.NOTE, "Lange Notiz", notes="Satz. " * 200)
    with session() as s:
        row = s.get(Item, note.id)
        row.summary = "Alt."
        row.summary_hash = "a summary of an older text"
    data = transfer.export_data()

    _restore(data)

    back = items_service.list_active(ItemType.NOTE)[0]
    assert back.id in {item.id for item in summaries.pending()}
