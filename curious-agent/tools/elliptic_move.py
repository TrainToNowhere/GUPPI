"""Corpus from E48: is "Rechnung Müller erst nächste Woche" a move of the existing entry?

Runs the real capture pipeline with the configured local model on a throwaway data dir:

    .venv/bin/python curious-agent/tools/elliptic_move.py /tmp/some-empty-dir

Each case seeds one open task due tomorrow 10:00, captures the sentence, then wipes the data.
"move": the seeded task got a new due date and nothing new was kept.
"new": something new was created and the seeded task kept its date.
Set 2 is held out from shaping the rule; re-run both after touching the move rule or the router.
Set 3 (E85, 2026-11-26) was written before appointments were let into the rule; `--set3` runs only it.
"""
import os
import sys
from datetime import datetime, timedelta

SET_1 = [
    ("move", "Rechnung Müller", "Rechnung Müller erst nächste Woche"),
    ("move", "Zahnarzt anrufen", "Zahnarzt anrufen doch erst Freitag"),
    ("move", "Steuererklärung abgeben", "Steuererklärung erst im Dezember"),
    ("move", "Reifen wechseln", "Reifen wechseln lieber am Samstag"),
    ("new", "Rechnung Müller", "Rechnung Meier erst nächste Woche"),
    ("new", "Zahnarzt anrufen", "Friseur anrufen erst Freitag"),
    ("new", "Reifen wechseln", "Reifen kaufen erst im Frühjahr"),
    ("new", "Präsentation vorbereiten", "Präsentation halten am Montag"),
]
SET_2 = [
    ("move", "Angebot Schulz", "Angebot Schulz verschiebt sich auf Montag"),
    ("move", "Präsentation vorbereiten", "Präsentation vorbereiten erst übermorgen"),
    ("move", "Fenster putzen", "Fenster putzen erst am Wochenende"),
    ("move", "Bericht an Jonas", "Bericht an Jonas kommt erst Donnerstag"),
    ("new", "Bericht an Jonas", "Bericht an Lisa erst Donnerstag"),
    ("new", "Fenster putzen", "Auto erst nächste Woche zur Inspektion"),
    ("new", "Angebot Schulz", "Urlaub erst im Juni planen"),
    ("new", "Steuererklärung abgeben", "Steuerberater erst im Januar anrufen"),
]

# E85: colibri writes a postponement as a new appointment. Written before the change; run once after it.
SET_3 = [
    ("move", "Steuerberater anrufen", "Steuerberater anrufen erst nächsten Dienstag"),
    ("move", "Auto waschen", "Auto waschen lieber am Sonntag"),
    ("move", "Geschenk für Mama kaufen", "Geschenk für Mama erst nächste Woche kaufen"),
    ("move", "Keller aufräumen", "Keller aufräumen verschieben auf Samstag"),
    ("new", "Auto waschen", "Werkstatt erst am Montag anrufen"),
    ("new", "Keller aufräumen", "Dachboden aufräumen erst im Januar"),
    ("new", "Steuerberater anrufen", "Termin beim Steuerberater erst am Freitag um 10"),
    ("new", "Geschenk für Mama kaufen", "Geschenk für Papa erst nächste Woche kaufen"),
]


def main() -> None:
    os.environ["GUPPI_DATA_DIR"] = sys.argv[1]
    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm.client import default_client
    from sqlalchemy import select

    from guppi.db.engine import session
    from guppi.db.models import Item, ItemType
    from guppi.pipeline import Pipeline
    from guppi.services import items as items_service

    pipeline = Pipeline(default_client())
    seed_due = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    sets = (("set 3 (held out, E85)", SET_3),) if "--set3" in sys.argv else (
        ("set 1", SET_1), ("set 2 (held out)", SET_2))
    for label, corpus in sets:
        good = 0
        for want, seed_title, sentence in corpus:
            seed = items_service.create(type=ItemType.TASK, title=seed_title, due_at=seed_due)
            summary = pipeline.process(sentence)
            after = items_service.get(seed.id)
            created = [items_service.get(c["id"]) for c in summary.get("created", [])]
            created = [c for c in created if c is not None]
            moved = after is not None and after.due_at != seed_due
            got = "move" if moved and not created else "new" if created and not moved else "mixed"
            good += got == want
            if got != want:
                print("MISS", want, "|", sentence, "->", got, after.due_at if after else None,
                      [(c.type.value, c.title, c.due_at) for c in created])
            with session() as s:
                ids = list(s.scalars(select(Item.id)))
            for item_id in ids:
                items_service.delete_permanently(item_id)
        print(f"{label}: {good}/{len(corpus)}")


if __name__ == "__main__":
    main()
