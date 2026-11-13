"""A backup keeps the plans: export and import carry the planner's columns.

The import gives every entry a new id, so a step's parent is found again
through the id it had in the export.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from guppi.db import engine as db_engine
from guppi.db.models import ItemType, PlanKind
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
