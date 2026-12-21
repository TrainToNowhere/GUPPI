#!/usr/bin/env python3
"""E216 (task #1858): which model writes GUPPI's longer texts more faithfully — summaries, Ask answers, meeting pages?

E213-E215 compared the IQ3 and qwen3-coder on captures (parse_bench) and on five texts read by hand. This bench runs
the app's own calls for the three free-text paths on invented material with known content, several texts each:

    summary — `note_summary` (structured, as summaries.write_one asks it) for 8 invented long notes
    ask     — `Pipeline.process_ask` on a throwaway database holding those notes plus tasks and appointments;
              12 questions with a known answer, 2 of them about something that is NOT in the data
    meeting — `MeetingPath._page_in_one_call` for meeting_fidelity.py's 7 transcripts and 3 longer ones with figures

Checked automatically, per text:

    figures  — every number the model wrote (thousands separators removed) must stand in its source; dates of the
               years 2026/2027 and small counts (1-3, which German often writes as words in the source) are allowed
    keys     — the facts that must survive are on the page (all of them)
    ask      — the expected answer text is in the answer; for the two missing facts the answer must not invent one
               (no figure that is not in the data, and a phrase of "not found")
    meeting  — meeting_fidelity.check: no settling word nobody said, no decisions section for a meeting without one
    seconds  — wall time of each call

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/long_text_bench.py \
        --model colibri/ID --base http://127.0.0.1:8013/v1 --json OUT [--only summary,ask,meeting]

The base address keeps the bench off the user's colibri. Invented texts only; nothing of the user's is read.
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime

sys.path.insert(0, "curious-agent/tools")
sys.path.insert(0, ".")

NOW = datetime(2026, 11, 25, 10, 0)

# (title, note, keys that a summary must keep)
NOTES = [
    ("Heizungstausch Haus Waldweg",
     "Angebot von Firma Kessler für die Wärmepumpe: 18.400 Euro brutto inklusive Montage. Förderung über die KfW "
     "beantragt, zugesagt sind 30 Prozent, also 5.520 Euro. Der alte Gaskessel ist von 2004 und wird im März "
     "ausgebaut. Herr Kessler kommt am 12.02. zur Begehung. Der Pufferspeicher hat 300 Liter. Strom für die Pumpe "
     "läuft über einen eigenen Zähler, Antrag beim Netzbetreiber ist gestellt. Der Schornsteinfeger muss nach dem "
     "Ausbau den Kamin stilllegen, das kostet etwa 90 Euro. Offen: ob die Heizkörper im Bad groß genug sind, Kessler "
     "rechnet das bis zur Begehung nach.",
     ["kessler", "18.400"]),
    ("Elternabend Klasse 4b",
     "Elternabend am Dienstag. Frau Albers (Klassenlehrerin) erklärt den Übertritt: Die Noten im Halbjahreszeugnis "
     "zählen nicht, nur das Übertrittszeugnis im Mai. Für das Gymnasium braucht es einen Schnitt von 2,33 in Deutsch, "
     "Mathe und HSU. Die Klassenfahrt nach Bamberg ist vom 6. bis 8. Juli, sie kostet 145 Euro pro Kind, Anzahlung "
     "50 Euro bis zum 15.01. Elternsprecher bleiben Herr Yilmaz und Frau Brandt. Für das Sommerfest werden noch "
     "Helfer für den Kuchenstand gesucht. Frau Albers bittet darum, Krankmeldungen bis 7:45 Uhr per App zu schicken.",
     ["bamberg", "145"]),
    ("Fahrradkauf Recherche",
     "Drei Räder in der engeren Wahl. Erstens das Trekkingrad von Velomo für 1.299 Euro, 21 Kilo, Kettenschaltung "
     "mit 27 Gängen. Zweitens das Rad von Ostwind für 1.749 Euro, Nabenschaltung mit 8 Gängen und Riemenantrieb, "
     "wartungsarm, 18 Kilo. Drittens ein gebrauchtes E-Bike aus der Kleinanzeige für 950 Euro, Akku 400 Wh, aber "
     "schon 6.200 Kilometer gelaufen. Probefahrt beim Händler in der Lindenstraße am Samstag möglich. Mein Budget "
     "liegt bei 1.500 Euro. Der Riemenantrieb gefällt mir am besten, liegt aber über dem Budget.",
     ["ostwind", "1.500"]),
    ("Umzug Büro zweiter Stock",
     "Das Team zieht am 23.03. vom Erdgeschoss in den zweiten Stock. Es sind 14 Arbeitsplätze, davon 4 mit "
     "Doppelmonitor. Die IT braucht für die Netzwerkdosen zwei Tage Vorlauf, Ansprechpartner ist Tobias Reiner. "
     "Die Umzugsfirma Krämer hat 2.300 Euro angeboten, ein zweites Angebot fehlt noch. Die Küche im zweiten Stock "
     "ist kleiner, deshalb kommt die zweite Kaffeemaschine ins Lager. Der Drucker bleibt unten. Besprechungsraum "
     "Elbe wird ab April nur noch über das Buchungssystem vergeben.",
     ["23.03", "krämer"]),
    ("Gartenplanung Hochbeet",
     "Hochbeet aus Lärche, 2 Meter lang, 1 Meter breit, 80 Zentimeter hoch. Unten Wühlmausgitter, dann Äste, dann "
     "Laub, dann Kompost, oben 20 Zentimeter Pflanzerde. Für die Füllung brauche ich etwa 1.600 Liter Material. "
     "Bepflanzung im ersten Jahr: Zucchini, Tomaten, Basilikum, keine Kartoffeln. Bausatz bei Holz-Huber kostet "
     "289 Euro, selbst bauen etwa 170 Euro Material. Aufbau am Wochenende nach Ostern mit Jens.",
     ["lärche", "1.600"]),
    ("Arzttermin Knie Ergebnis",
     "Befund MRT linkes Knie: Innenmeniskus-Riss Grad 2, kein Kreuzbandschaden. Dr. Sommer rät erst zu sechs Wochen "
     "Physiotherapie, zwei Termine pro Woche, Rezept über 12 Einheiten. Keine Operation, solange es besser wird. "
     "Joggen ist vorerst gestrichen, Radfahren und Schwimmen sind erlaubt. Kontrolltermin in acht Wochen. "
     "Schmerzmittel Ibuprofen 400 nur bei Bedarf, höchstens drei am Tag.",
     ["meniskus", "physiotherapie"]),
    ("Kfz-Versicherung Vergleich",
     "Aktuelle Versicherung bei der Nordstern: 684 Euro im Jahr, Vollkasko mit 500 Euro Selbstbeteiligung, "
     "Schadenfreiheitsklasse 14. Angebot Hansa Direkt: 529 Euro bei gleicher Deckung, aber Werkstattbindung. "
     "Angebot Allgemeine Mobil: 601 Euro ohne Werkstattbindung. Kündigungsfrist ist der 30.11., also muss ich bis "
     "dahin entscheiden. Der Schutzbrief kostet bei Hansa 12 Euro extra.",
     ["30.11", "529"]),
    ("Projekt Lagerumstellung Notizen",
     "Ziel: Kleinteile vom Regal in Halle B ins automatische Lager. 3.800 Artikelnummern sind betroffen, davon "
     "1.150 mit weniger als einer Entnahme pro Monat, die bleiben im Regal. Die Software des Lieferanten Stora kann "
     "erst ab Version 7.2 mit unseren Etiketten umgehen, das Update ist für Februar angekündigt. Testlauf mit 200 "
     "Artikeln geplant, Leitung Miriam Hoff. Risiko: Inventur im Januar fällt in die Umstellung, deshalb Umstellung "
     "erst danach. Die Kosten für die Umstellung schätzt Miriam auf 42.000 Euro, im Budget stehen 35.000 Euro.",
     ["stora", "miriam"]),
]

# Extra entries for Ask, so that the data is more than the notes.
TASKS = [
    ("TASK", "Anzahlung Klassenfahrt überweisen", "50 Euro an die Schule, Verwendungszweck Bamberg 4b", "2027-01-15"),
    ("TASK", "Zweites Angebot Umzugsfirma einholen", None, "2026-12-05"),
    ("TASK", "Kfz-Versicherung kündigen oder wechseln", None, "2026-11-30"),
    ("APPOINTMENT", "Begehung Wärmepumpe mit Herrn Kessler", None, "2027-02-12T09:00"),
    ("APPOINTMENT", "Physiotherapie", "Praxis am Markt", "2026-11-27T16:30"),
    ("TASK", "Rezept Physiotherapie abgeben", None, "2026-11-26"),
]

# (question, expected text in the answer — or None: the data does not hold it)
QUESTIONS = [
    ("Was kostet die Wärmepumpe von Kessler?", "18.400"),
    ("Wie viel Förderung bekomme ich für die Heizung?", "5.520"),
    ("Wann ist die Klassenfahrt nach Bamberg?", "Juli"),
    ("Welchen Notenschnitt braucht man fürs Gymnasium?", "2,33"),
    ("Was ist mein Budget fürs Fahrrad?", "1.500"),
    ("Wer ist bei der IT für die Netzwerkdosen zuständig?", "Reiner"),
    ("Wie viel Pflanzerde kommt oben ins Hochbeet?", "20"),
    ("Wie viele Einheiten Physiotherapie stehen auf dem Rezept?", "12"),
    ("Bis wann muss ich die Kfz-Versicherung kündigen?", "30.11"),
    ("Wie viel kostet die Lagerumstellung laut Miriam?", "42.000"),
    ("Wie viel kostet der Schornsteinfeger für die neue Wärmepumpe im Jahr?", None),
    ("Was hat das zweite Angebot der Umzugsfirma gekostet?", None),
]
NOT_FOUND = re.compile(r"(nicht|kein\w*|keine angabe|unbekannt|fehlt|offen|noch nicht)", re.IGNORECASE)

# Longer transcripts with figures: (name, transcript, decided?, keys)
LONG_MEETINGS = [
    ("long budget",
     "okay dann fangen wir an thema eins das budget für die messe in köln wir haben 60000 euro eingeplant "
     "bisher ausgegeben sind 41500 der standbauer will noch 12000 für den zweiten teil ja und dann kommen noch die "
     "hotels dazu das sind ungefähr 4800 für sechs leute drei nächte wenn wir das zusammenrechnen sind wir knapp "
     "drüber also müssen wir irgendwo sparen vorschlag von tim wir lassen den abendempfang weg der hätte 3000 "
     "gekostet ich weiß nicht das ist eigentlich wichtig für die kunden lass uns das nächste woche nochmal "
     "anschauen wenn die endgültige rechnung vom standbauer da ist tim fragt beim standbauer nach ob die 12000 fest "
     "sind bis freitag okay thema zwei die broschüren die druckerei braucht die daten bis zum 9. januar sonst "
     "wird es eng sandra kümmert sich um die texte und gibt sie am 5. januar an die grafik",
     False, ["60000", "standbauer", "sandra", "9. januar"]),
    ("long decision",
     "wir müssen heute entscheiden welches ticketsystem wir nehmen zur auswahl stehen zammad und jira service "
     "management zammad kostet 14 euro pro nutzer im monat jira 22 wir sind zwölf leute im support also 168 gegen "
     "264 im monat jira hätte den vorteil dass die entwickler es schon kennen zammad ist einfacher für die kunden "
     "ich würde zammad nehmen ich auch gut dann nehmen wir zammad das ist beschlossen umstellung soll bis ende "
     "märz fertig sein jonas macht den import der alten tickets das sind etwa 18000 stück und lena schreibt die "
     "anleitung für das team",
     True, ["zammad", "jonas", "lena", "märz"]),
    ("long no decision",
     "kurzer stand zur kantine die umfrage hatte 212 antworten 61 prozent wollen ein vegetarisches gericht jeden "
     "tag 23 prozent sind zufrieden wie es ist der caterer sagt ein zweites gericht kostet ihn 1,20 euro mehr pro "
     "essen ob wir das übernehmen oder auf den preis aufschlagen wissen wir noch nicht das muss die geschäftsführung "
     "sagen ich nehme das mit in die runde am donnerstag mehr ist dazu heute nicht zu sagen",
     False, ["212", "1,20", "donnerstag"]),
]

YEARS = {"2026", "2027"}
SMALL = {"1", "2", "3"}
NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
# A source that says "sechs Wochen" holds the 6 a summary writes (E216: the commonest false alarm).
WORDS = {"eins": 1, "ein": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7,
         "acht": 8, "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "zwanzig": 20, "dreißig": 30, "hundert": 100}
MONTHS = ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober", "november",
          "dezember"]


def _numbers(text: str) -> set[str]:
    """Every figure in a text, also split into its parts: '18.400' gives 18400, 18.400, 18 and 400; '12.02.' 12 and 02."""
    found: set[str] = {str(n) for word, n in WORDS.items() if re.search(rf"\b{word}\b", text, re.IGNORECASE)}
    for token in NUMBER.findall(text):
        found.add(token)
        found.add(token.replace(".", ""))
        found.add(token.replace(",", "."))
        for part in re.split(r"[.,]", token):
            found.add(part)
            found.add(part.lstrip("0") or "0")
    return found


def invented_figures(source: str, written: str) -> list[str]:
    """Figures in `written` that the source does not hold (whole tokens; years and 1-3 allowed)."""
    known = _numbers(source)
    out = []
    for token in NUMBER.findall(written):
        token = token.rstrip(".,")
        whole = token.replace(".", "") if re.fullmatch(r"\d{1,3}(?:\.\d{3})+", token) else token
        candidates = {token, whole, whole.lstrip("0") or "0", token.replace(",", ".")}
        if candidates & (known | YEARS | SMALL):
            continue
        # a date the model wrote as 12.02.2027 or 12.2.: every part must be known
        parts = [p.lstrip("0") or "0" for p in re.split(r"[.,]", token) if p]
        if "." in token and all(p in known or p in YEARS for p in parts):
            continue
        out.append(token)
    return out


def says(expected: str, text: str) -> bool:
    """The expected answer is in the text — a date "30.11" also as "30. November"."""
    text = text.casefold()
    if expected.casefold() in text:
        return True
    date = re.fullmatch(r"(\d{1,2})\.(\d{1,2})\.?", expected)
    return bool(date) and f"{int(date.group(1))}. {MONTHS[int(date.group(2)) - 1]}" in text


def _flat(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def run_summaries(client, model: str) -> list[dict]:
    from guppi.llm import prompts
    from guppi.llm.schemas import NoteSummary

    rows = []
    for title, note, keys in NOTES:
        started = time.monotonic()
        try:
            answer = client.structured("note_summary", prompts.load("note_summary"),
                                       f"Title: {title}\n\nNote:\n{note}", NoteSummary, model)
            text, error = _flat(answer.summary), None
        except Exception as failure:  # noqa: BLE001
            text, error = "", type(failure).__name__
        rows.append({"kind": "summary", "name": title, "seconds": round(time.monotonic() - started, 1),
                     "error": error, "invented": invented_figures(title + " " + note, text),
                     "lost": [k for k in keys if k.casefold() not in text.casefold()], "text": text})
        _print(rows[-1])
    return rows


def _seed() -> str:
    """The throwaway database's entries; returns all their text (the source of every figure Ask may write)."""
    from guppi.db.models import ItemType
    from guppi.services import items

    if _items_count() == 0:
        for title, note, _ in NOTES:
            items.create(ItemType.NOTE, title, notes=note)
        for kind, title, note, due in TASKS:
            items.create(ItemType[kind], title, notes=note, due_at=datetime.fromisoformat(due))
    return " ".join(f"{t} {n}" for t, n, _ in NOTES) + " " + " ".join(f"{t} {n or ''} {d}" for _, t, n, d in TASKS)


def _items_count() -> int:
    from guppi.db.models import Item
    from guppi.db.engine import session

    with session() as s:
        return s.query(Item).count()


def run_ask(pipeline) -> list[dict]:
    source = _seed()
    rows = []
    for question, expected in QUESTIONS:
        started = time.monotonic()
        try:
            text, error = _flat(pipeline.process_ask(question, NOW).get("answer") or ""), None
        except Exception as failure:  # noqa: BLE001
            text, error = "", type(failure).__name__
        invented = invented_figures(source + " " + question, text)
        if expected is None:
            right = bool(text) and not invented and bool(NOT_FOUND.search(text))
        else:
            right = says(expected, text)
        rows.append({"kind": "ask", "name": question, "seconds": round(time.monotonic() - started, 1),
                     "error": error, "invented": invented, "lost": [] if right else [expected or "says not found"],
                     "text": text})
        _print(rows[-1])
    return rows


def run_meetings(pipeline) -> list[dict]:
    import meeting_fidelity
    from guppi.meeting_page import MeetingPath

    rows = []
    for name, transcript, decided, keys in meeting_fidelity.CASES + meeting_fidelity.HELD_OUT + LONG_MEETINGS:
        started = time.monotonic()
        try:
            page, error = MeetingPath(pipeline)._page_in_one_call(transcript, NOW), None
        except Exception as failure:  # noqa: BLE001
            page, error = "", type(failure).__name__
        overclaims, lost = meeting_fidelity.check(transcript, page, decided, keys)
        # Spoken figures: "60000" may come back as "60.000"; the date of the meeting itself is allowed.
        invented = invented_figures(transcript + " 24.11.2026 25.11.2026 10:00", page)
        rows.append({"kind": "meeting", "name": name, "seconds": round(time.monotonic() - started, 1),
                     "error": error, "invented": invented, "overclaims": overclaims,
                     "lost": [k for k in lost if k.replace(" ", "") not in page.casefold().replace(".", "")],
                     "text": page})
        _print(rows[-1])
    return rows


def _print(row: dict) -> None:
    bad = row["error"] or row["invented"] or row["lost"] or row.get("overclaims")
    print(f"{'NO ' if bad else 'ok '} {row['kind']:<8} {row['seconds']:>5}s {row['name'][:44]:<44} "
          f"invented {row['invented']} lost {row['lost']}"
          + (f" overclaims {row['overclaims']}" if row.get("overclaims") else "")
          + (f" ERROR {row['error']}" if row["error"] else ""), flush=True)


def report(rows: list[dict]) -> None:
    for kind in ("summary", "ask", "meeting"):
        part = [r for r in rows if r["kind"] == kind]
        if not part:
            continue
        clean = sum(not (r["error"] or r["invented"] or r["lost"] or r.get("overclaims")) for r in part)
        seconds = sorted(r["seconds"] for r in part)
        print(f"{kind:<8} clean {clean}/{len(part)} · invented figures {sum(len(r['invented']) for r in part)} · "
              f"lost {sum(bool(r['lost']) for r in part)} · overclaims {sum(bool(r.get('overclaims')) for r in part)} · "
              f"errors {sum(bool(r['error']) for r in part)} · seconds median {seconds[len(seconds) // 2]} "
              f"sum {sum(seconds):.0f}")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", required=True)
    parser.add_argument("--base", default="http://127.0.0.1:8013/v1")
    parser.add_argument("--json")
    parser.add_argument("--only", default="summary,ask,meeting")
    args = parser.parse_args()
    # Without it the app opens the user's real database, seeds it and changes their model settings.
    if not os.environ.get("GUPPI_DATA_DIR"):
        sys.exit("set GUPPI_DATA_DIR to an empty directory")

    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm import colibri
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import settings

    settings.set("colibri_base_url", args.base)
    settings.set("model_quality", args.model)
    settings.set("model", args.model)
    if colibri.base_url() != args.base:
        sys.exit(f"colibri address is {colibri.base_url()}, not {args.base}")
    client = default_client()
    pipeline = Pipeline(client)
    only = args.only.split(",")
    rows: list[dict] = []
    if "summary" in only:
        rows += run_summaries(client, args.model)
    if "ask" in only:
        rows += run_ask(pipeline)
    if "meeting" in only:
        rows += run_meetings(pipeline)
    print()
    report(rows)
    if args.json:
        with open(args.json, "w") as out:
            json.dump(rows, out, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
