"""E56: "Präsentation ist fertig" — a report of a state becomes a new entry instead of ticking one off.

E55 measured 12 of 28 commands wrong, both with the router and without, and almost all of them were reports of a
state: "ist fertig", "gebucht", "ist da", "durch". This replays each sentence through the real pipeline on a fresh
database seeded with the open entries a user would have, and checks what happened:

    done    — the expected entry is ticked off (or moved, for a postponement) and no new entry stands next to it
    new     — a look-alike sentence that IS new: a new entry exists and nothing was ticked off

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/state_reports.py [MODEL] [--held-out]

The throwaway database is emptied before every case.
"""
import sys

# (sentence, open entries before, expected: title ticked off — or None for "this is new")
CASES = [
    ("Präsentation ist fertig", ["Präsentation für den Kunden vorbereiten", "Rechnung Müller schreiben"],
     "Präsentation für den Kunden vorbereiten"),
    ("Flug gebucht", ["Flug nach Hamburg buchen", "Hotel suchen"], "Flug nach Hamburg buchen"),
    ("Kostenvoranschlag ist da", ["Kostenvoranschlag für die Küche einholen"], "Kostenvoranschlag für die Küche einholen"),
    ("Bewerbung Klein durch", ["Bewerbung von Frau Klein durchsehen", "Bewerbung Weber absagen"],
     "Bewerbung von Frau Klein durchsehen"),
    ("Druckfreigabe ist raus", ["Druckfreigabe für Flyer A5 erteilen"], "Druckfreigabe für Flyer A5 erteilen"),
    ("Herrn Weber hab ich erreicht", ["Herrn Weber zurückrufen"], "Herrn Weber zurückrufen"),
    ("Paket abgeholt", ["Paket bei der Post abholen"], "Paket bei der Post abholen"),
    ("Angebot Stadtwerke erledigt", ["Angebot für die Stadtwerke kalkulieren"], "Angebot für die Stadtwerke kalkulieren"),
    ("Präsentation fertig", ["Präsentation für den Vertrieb", "Präsentation für die Messe"], "AMBIGUOUS"),
    # look-alikes that are new: nothing may be ticked off
    ("Paket abholen", ["Paket bei der Post abholen"], None),
    ("Neue Präsentation für die Messe vorbereiten", ["Präsentation für den Kunden vorbereiten"], None),
    ("Flug nach Berlin buchen", ["Flug nach Hamburg buchen"], None),
    ("Gedanken zum Angebot für die Stadtwerke", ["Angebot für die Stadtwerke kalkulieren"], None),
]

# Written after the rule (E56), run once, not tuned on.
HELD_OUT = [
    ("Steuererklärung abgegeben", ["Steuererklärung 2025 machen"], "Steuererklärung 2025 machen"),
    ("Reifen sind gewechselt", ["Reifenwechsel beim Autohaus"], "Reifenwechsel beim Autohaus"),
    ("Vertrag unterschrieben", ["Mietvertrag unterschreiben", "Vertrag Strom kündigen"], "AMBIGUOUS"),
    ("Mama angerufen", ["Mama anrufen wegen Weihnachten"], "Mama anrufen wegen Weihnachten"),
    ("Bericht ist abgeschickt", ["Quartalsbericht an Lisa schicken"], "Quartalsbericht an Lisa schicken"),
    ("Mama wegen Weihnachten anrufen", ["Mama anrufen wegen Ostern"], None),
    ("Bericht für das neue Quartal schreiben", ["Quartalsbericht an Lisa schicken"], None),
    ("Geschenk für Jonas besorgt", ["Geschenk für Jonas kaufen"], "Geschenk für Jonas kaufen"),
]


def run_case(sentence: str, seeds: list[str], expected) -> tuple[bool, str]:
    from guppi.db.models import ItemType
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import items as items_service

    ids = {title: items_service.create(ItemType.TASK, title).id for title in seeds}
    summary = Pipeline(default_client()).process(sentence)
    done = [title for title, item_id in ids.items() if items_service.get(item_id).done]
    created = [entry["title"] for entry in summary["created"]]
    if expected is None:
        ok = bool(created) and not done
    elif expected == "AMBIGUOUS":
        ok = not done  # two candidates: ticking one off is a guess — it must not happen
    else:
        ok = done == [expected] and not created
    return ok, f"done {done} created {created} unresolved {len(summary['unresolved'])}"


def main() -> None:
    model = next((a for a in sys.argv[1:] if not a.startswith("--")), "gemma4:e4b")
    cases = HELD_OUT if "--held-out" in sys.argv else CASES
    from guppi.bootstrap import init_app

    init_app()
    from guppi.db.engine import session
    from guppi.db.models import Item
    from guppi.services import settings

    settings.set("model_standard", model)
    settings.set("model_router", "")
    hits = 0
    for sentence, seeds, expected in cases:
        # Empty before each case: one case's entries must not be another's twins.
        with session() as s:
            s.query(Item).delete()
        ok, what = run_case(sentence, seeds, expected)
        hits += ok
        kind = "new" if expected is None else ("ambi" if expected == "AMBIGUOUS" else "done")
        print(f"{'ok ' if ok else 'NO '} {kind:<4} {sentence:<45} {what}", flush=True)
    print(f"\n{model}: {hits}/{len(cases)}")


if __name__ == "__main__":
    main()
