"""A plan step's bar stays whole when something else moves its due date.

Two places change `due_at` without the planner: the recurrence roll and a
change arriving over the mail sync. Neither may leave a step that ends before
it starts, or lift it out of its plan.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta

from test_mail_sync import configure

from guppi.db.models import PlanKind
from guppi.services import items as items_service
from guppi.services import mail_sync, planner, recurrence

D = datetime(2027, 1, 4, 9, 0)


def test_roll_carries_plan_and_shifts_start():
    plan = planner.create_plan("J", PlanKind.YEAR, D, D + timedelta(days=365))
    item = planner.add_entry(plan.id, "laufen", start_at=D - timedelta(days=8), due_at=D - timedelta(days=7))
    items_service.update(item.id, recurrence="weekly:1")

    recurrence.roll(now=D)

    open_steps = [step for step, _ in planner.plan_tree(plan.id)["entries"] if not step.done]
    assert len(open_steps) == 1
    follow = open_steps[0]
    assert follow.id != item.id
    assert follow.due_at > D
    assert follow.due_at - follow.start_at == timedelta(days=1)


def test_roll_of_a_plain_entry_stays_plain():
    item = items_service.create(type=planner.ItemType.TASK, title="x", due_at=D - timedelta(days=1))
    items_service.update(item.id, recurrence="daily:1")
    recurrence.roll(now=D)
    follow = [i for i in items_service.list_active(planner.ItemType.TASK) if not i.done]
    assert all(i.parent_id is None and i.start_at is None for i in follow)


def _import(item, monkeypatch, **changes):
    snapshot = mail_sync._wire_item(item)
    snapshot.update(changes)
    event = {
        "v": 1,
        "kind": "items",
        "eventId": "event-plan-1",
        "instance": "other-device",
        "createdAt": int(datetime.now().timestamp() * 1000),
        "items": [snapshot],
    }
    body = mail_sync.encrypt("correct horse battery staple", json.dumps(event, ensure_ascii=False))
    monkeypatch.setattr(mail_sync, "imap_fetch", lambda c, since, limit=300: [body])
    assert mail_sync.pull_new() == 1


def test_sync_snapshot_keeps_start_before_due_and_the_plan(monkeypatch):
    configure()
    plan = planner.create_plan("J", PlanKind.YEAR, D, D + timedelta(days=365))
    item = planner.add_entry(plan.id, "x", start_at=D + timedelta(days=5), due_at=D + timedelta(days=6))

    _import(item, monkeypatch, dueAt=int((D + timedelta(days=1)).timestamp() * 1000))

    after = items_service.get(item.id)
    assert after.parent_id == plan.id
    assert after.due_at == D + timedelta(days=1)
    assert after.start_at == D  # the bar kept its length of one day
