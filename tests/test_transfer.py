import json
from datetime import datetime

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

    # Import into a DB that already holds the originals: ids must be reassigned.
    report = transfer.import_from_file(path)

    assert report.items == 2
    titles = [i.title for i in items_service.list_active()]
    assert titles.count("Erste") == 2
    copy = [i for i in items_service.list_active(ItemType.TASK) if i.id != a.id][0]
    assert copy.due_at == datetime(2026, 8, 10, 9, 0) and copy.tags == ["x"]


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


def test_import_rejects_non_object_payload(tmp_path):
    path = tmp_path / "bad.json"
    path.write_text(json.dumps([1, 2, 3]), encoding="utf-8")
    try:
        transfer.import_from_file(path)
    except ValueError:
        return
    raise AssertionError("expected ValueError for a non-object payload")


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
    item = items_service.create(ItemType.APPOINTMENT, "Urlaub", due_at=datetime(2026, 12, 24))
    items_service.update(item.id, all_day=True)

    _restore(transfer.export_data())

    assert items_service.list_active(ItemType.APPOINTMENT)[0].all_day is True


def test_a_mirror_comes_back_as_a_mirror():
    with session() as s:
        s.add(Item(type=ItemType.APPOINTMENT, title="Jour fixe", due_at=datetime(2026, 12, 1, 10, 0),
                   external_source="ics", external_id="uid-1@20261201T100000"))

    _restore(transfer.export_data())

    restored = items_service.list_active(ItemType.APPOINTMENT)[0]
    assert (restored.external_source, restored.external_id) == ("ics", "uid-1@20261201T100000")


def test_a_mirror_already_here_is_skipped_not_doubled():
    with session() as s:
        s.add(Item(type=ItemType.APPOINTMENT, title="Jour fixe", due_at=datetime(2026, 12, 1, 10, 0),
                   external_source="ics", external_id="uid-1@20261201T100000"))
    data = transfer.export_data()

    report = transfer.import_data(data)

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
