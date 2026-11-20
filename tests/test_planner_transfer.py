"""A backup keeps the plans: export and import carry the planner's columns.

The import gives every entry a new id, so a step's parent is found again
through the id it had in the export.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from guppi.db import engine as db_engine
from sqlalchemy import select

from guppi.db.models import Item, ItemType, PlanKind
from guppi.services import items as items_service
from guppi.services import planner, transfer

D = datetime(2027, 1, 4, 9, 0)


def _step(plan_id, title, parent_id=None, **fields):
    """A task attached to a plan (below `parent_id` when given), with planner fields set."""
    item = items_service.create(type=ItemType.TASK, title=title)
    planner.attach(plan_id, item.id)
    if parent_id is not None:
        planner.set_parent(item.id, parent_id)
    return planner.update_item(item.id, **fields) if fields else items_service.get(item.id)


def test_round_trip_keeps_plan_tree_spans_and_milestones(tmp_path):
    plan = planner.create_plan("Umzug", PlanKind.WEEK, D, D + timedelta(days=6))
    phase = _step(plan.id, "Packen", start_at=D, due_at=D + timedelta(days=2))
    _step(plan.id, "Kartons", parent_id=phase.id, start_at=D, due_at=D + timedelta(days=1))
    _step(plan.id, "Fertig", due_at=D + timedelta(days=5), is_milestone=True)
    data = transfer.export_data()

    db_engine.init_db(f"sqlite:///{tmp_path}/restored.db")
    # The new database gets other ids for the same entries.
    planner.create_plan("Platzhalter", PlanKind.DAY, D, D)
    transfer.import_data(data)

    restored = [p for p in planner.list_plans() if p.title == "Umzug"]
    assert len(restored) == 1
    root = restored[0]
    assert root.type is ItemType.GOAL and root.plan_kind is PlanKind.WEEK
    assert (root.start_at, root.due_at) == (D, D + timedelta(days=6))
    tree = planner.plan_tree(root.id)
    shape = [(item.title, depth, item.start_at, item.is_milestone) for item, depth in tree["entries"]]
    assert shape == [
        ("Packen", 1, D, False),
        ("Kartons", 2, D, False),
        ("Fertig", 1, None, True),
    ]


def test_parent_missing_from_the_payload_is_dropped():
    payload = {"items": [
        {"id": 7, "type": "TASK", "title": "Waise", "parent_id": 999},
    ]}
    transfer.import_data(payload)
    from guppi.services import items as items_service

    orphan = [i for i in items_service.list_active(ItemType.TASK) if i.title == "Waise"][0]
    assert orphan.parent_id is None


def test_unknown_plan_kind_is_ignored():
    transfer.import_data({"items": [{"id": 1, "type": "GOAL", "title": "x", "plan_kind": "DECADE"}]})
    assert planner.list_plans() == []


def _entry(id, title, **fields):
    return {"id": id, "type": "TASK", "title": title, **fields}


PLAN = {"type": "GOAL", "plan_kind": "WEEK", "start_at": "2027-01-04T00:00:00", "due_at": "2027-01-10T23:59:00"}


def _by_title(title):
    with db_engine.session() as s:
        item = s.scalars(select(Item).where(Item.title == title)).first()
        s.expunge(item)
        return item


def test_import_drops_self_parents_and_loops():
    transfer.import_data({"items": [
        {"id": 1, "title": "Plan", **PLAN},
        _entry(2, "Self", parent_id=2),
        _entry(3, "A", parent_id=4),
        _entry(4, "B", parent_id=3),
        _entry(5, "Good", parent_id=1),
    ]})
    plan = _by_title("Plan")
    assert _by_title("Good").parent_id == plan.id
    for title in ("Self", "A", "B"):
        assert _by_title(title).parent_id is None
    assert planner.plan_tree(plan.id) is not None  # and it terminates


def test_import_keeps_only_parents_that_lead_to_a_plan():
    transfer.import_data({"items": [
        _entry(1, "Loose parent"),
        _entry(2, "Under loose", parent_id=1),
        {"id": 3, "title": "Plan", **PLAN},
        _entry(4, "Phase", parent_id=3),
        _entry(5, "Deep", parent_id=4),
        {"id": 6, "title": "Nested plan", "parent_id": 3, **PLAN},
        _entry(7, "Dangling", parent_id=99),
    ]})
    assert _by_title("Under loose").parent_id is None
    assert _by_title("Deep").parent_id == _by_title("Phase").id
    assert _by_title("Nested plan").parent_id is None
    assert _by_title("Dangling").parent_id is None


def test_import_rejects_a_plan_without_a_period():
    report = transfer.import_data({"items": [
        {"id": 1, "type": "GOAL", "title": "No dates", "plan_kind": "WEEK"},
        {"id": 2, "type": "GOAL", "title": "Backwards", "plan_kind": "WEEK",
         "start_at": "2027-01-10T00:00:00", "due_at": "2027-01-04T00:00:00"},
    ]})
    assert report.items == 0 and report.skipped_invalid == 2


def test_plan_walks_stop_on_a_loop_written_straight_into_the_database():
    plan = planner.create_plan("Loop", PlanKind.WEEK, D, D + timedelta(days=6))
    one = _step(plan.id, "one")
    items_service.update(plan.id, parent_id=one.id)  # bypasses every check: plan <-> one
    assert planner.plan_tree(plan.id) is not None
    with db_engine.session() as s:
        planner._sync_plan_done(s, s.get(Item, plan.id))
