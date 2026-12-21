"""A throwaway GUPPI with invented data, to look at a page in a browser.

Starts a fresh instance on its own ``GUPPI_DATA_DIR`` — no background runtime
(no reminders, no syncs, no autostart, so nothing of the user's is touched) —
and serves the built web UI, so a page can be opened and watched. The database
is created empty and seeded with a handful of invented entries that make the
overview and the calendar interesting: whole-day and timed appointments, a
span over midnight, open and overdue tasks.

    .venv/bin/python curious-agent/tools/ui_instance.py [port]

It blocks until Ctrl-C; the work directory is printed first so it can be
removed afterwards.
"""

from __future__ import annotations

import os
import sys
import tempfile
import threading
import time
from datetime import datetime, time as clock_time, timedelta
from pathlib import Path

PORT = 8799


def seed() -> None:
    from guppi.db.models import ItemType, Priority
    from guppi.services import items

    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    day = timedelta(days=1)
    at = lambda hours, minutes=0: today + timedelta(hours=hours, minutes=minutes)

    items.create(ItemType.APPOINTMENT, "Urlaub", category="Freizeit",
                 due_at=today, end_at=today + day, all_day=True)
    items.create(ItemType.APPOINTMENT, "Wandertage", category="Freizeit",
                 due_at=today, end_at=today + 3 * day, all_day=True)
    items.create(ItemType.APPOINTMENT, "Team-Meeting", category="Arbeit",
                 due_at=at(9), end_at=at(10))
    items.create(ItemType.APPOINTMENT, "Nachtschicht", category="Arbeit",
                 due_at=at(22), end_at=today + day + timedelta(hours=6))
    items.create(ItemType.APPOINTMENT, "Mittagessen", category="Freizeit",
                 due_at=at(12, 30), end_at=at(13, 30))
    items.create(ItemType.TASK, "Bericht abgeben", category="Arbeit",
                 due_at=at(14), priority=Priority.HIGH)
    items.create(ItemType.TASK, "Rechnung prüfen", category="Arbeit",
                 due_at=today - day, priority=Priority.HIGH)
    items.create(ItemType.TASK, "Blumen gießen", category="Haushalt",
                 priority=Priority.LOW)

    # Shopping: articles bought often (Butter twice, Milch twice, in the last
    # two months) and two open items that are the same thing.
    def bought(title, days_ago, list_name="Einkauf"):
        item = items.create(ItemType.SHOPPING_ITEM, title, category=list_name)
        items.update(item.id, done=True, done_at=datetime.now() - timedelta(days=days_ago))

    bought("Butter", 3)
    bought("250 g Butter", 25)
    bought("Milch", 5)
    bought("1 l Milch", 40)
    bought("Toilettenpapier", 10)
    items.create(ItemType.SHOPPING_ITEM, "250 g Mehl", category="Backen")
    items.create(ItemType.SHOPPING_ITEM, "Mehl", category="Backen")
    items.create(ItemType.SHOPPING_ITEM, "Äpfel", category="Einkauf")

    # A plan with a few steps, so the planner view has something to draw.
    from guppi.db.models import PlanKind
    from guppi.services import planner

    plan_start = today + day
    plan = planner.create_plan("Wochenend-Projekt", PlanKind.WEEK, plan_start, plan_start + 5 * day)
    for offset, title in enumerate(["Radtour planen", "Einkauf besorgen", "Wohnung putzen", "Karten schreiben"]):
        step = items.create(ItemType.TASK, title, category="Haushalt")
        planner.attach(plan.id, step.id)
        planner.update_item(step.id, start_at=plan_start + offset * day,
                            due_at=plan_start + offset * day + timedelta(hours=6))


def main(port: int = PORT) -> None:
    work = Path(tempfile.mkdtemp(prefix="guppi-ui-"))
    os.environ["GUPPI_DATA_DIR"] = str(work)
    os.environ.pop("GUPPI_ACCESS_TOKEN", None)

    from guppi.bootstrap import init_app
    from guppi.web.app import create_app
    import uvicorn

    init_app()
    seed()
    app = create_app(start_runtime=False)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True, name="guppi-ui").start()

    print(f"workdir: {work}", flush=True)
    print(f"GUPPI frontend: http://127.0.0.1:{port}/", flush=True)
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        server.should_exit = True


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else PORT)
