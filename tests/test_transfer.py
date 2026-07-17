import json
from datetime import datetime

from workplanner.db.engine import session
from workplanner.db.models import Item, ItemLink, ItemType, LinkRelation, Priority
from workplanner.services import items as items_service
from workplanner.services import transfer


def test_export_includes_archive_and_links():
    kept = items_service.create(ItemType.TASK, "Aktiv", tags=["a"], priority=Priority.HIGH)
    gone = items_service.create(ItemType.IDEA, "Archiviert")
    items_service.archive(gone.id)
    with session() as s:
        s.add(ItemLink(a_id=kept.id, b_id=gone.id, relation=LinkRelation.RELATED))

    data = transfer.export_data()

    assert {i["title"] for i in data["items"]} == {"Aktiv", "Archiviert"}
    archived = next(i for i in data["items"] if i["title"] == "Archiviert")
    assert archived["archived_at"] is not None
    assert data["links"] == [{"a_id": kept.id, "b_id": gone.id, "relation": "RELATED"}]


def test_export_import_roundtrip_through_file(tmp_path):
    a = items_service.create(ItemType.TASK, "Erste", due_at=datetime(2026, 8, 10, 9, 0), tags=["x"])
    b = items_service.create(ItemType.NOTE, "Zweite", notes="Details")
    with session() as s:
        s.add(ItemLink(a_id=a.id, b_id=b.id, relation=LinkRelation.PART_OF))
    path = tmp_path / "export.json"
    transfer.export_to_file(path)

    # Import into a DB that already holds the originals: ids must be reassigned.
    report = transfer.import_from_file(path)

    assert report.items == 2 and report.links == 1
    titles = [i.title for i in items_service.list_active()]
    assert titles.count("Erste") == 2
    copy = [i for i in items_service.list_active(ItemType.TASK) if i.id != a.id][0]
    assert copy.due_at == datetime(2026, 8, 10, 9, 0) and copy.tags == ["x"]
    with session() as s:
        assert s.query(ItemLink).count() == 2
        assert s.query(ItemLink).filter_by(a_id=copy.id).one().relation == LinkRelation.PART_OF


def test_android_import_skips_shopping_items_and_maps_camel_case():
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
            {"id": "2", "itemType": "SHOPPING_ITEM", "title": "Milch"},
            {"id": "3", "itemType": "NOTE", "title": "Wissen", "note": "Text"},
            {"id": "4", "itemType": "TASK"},  # no title — unusable
        ],
        "links": [
            {"aId": "1", "bId": "3", "relation": "SAME_TOPIC"},
            {"aId": "1", "bId": "2", "relation": "RELATED"},  # points at the skipped shopping item
        ],
    }

    report = transfer.import_data(payload)

    assert report.items == 2
    assert report.skipped_shopping == 1
    assert report.skipped_invalid == 2  # the untitled task and the dangling link
    assert report.links == 1
    titles = {i.title for i in items_service.list_active()}
    assert titles == {"Ticket anlegen", "Wissen"}
    task = items_service.list_active(ItemType.TASK)[0]
    assert task.tags == ["jira", "backend"]
    assert task.due_at == datetime.fromtimestamp(1786000000000 / 1000)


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
