"""E53: may a rule skip the router? (E9, E41 — answered "not worth it" for "a few seconds".)

Real data (2026-11-24, aggregates): a capture waits 22.6 s (median); the router is 6.7 s of it — 30 % — and in 66 of
66 real captures it decided "new entries". The rule only ever says "plainly new"; anything else goes to the router as
before. So the one error that matters is a command or a question the rule calls new (it would become an entry instead
of being carried out or answered). No model is needed to measure that.

    .venv/bin/python curious-agent/tools/route_rule.py [REAL_COPY_OF_guppi.db]

With a real copy it also prints the share of real captures that would skip the router (counts only, no text).
"""
import sqlite3
import sys

# (sentence, what it is) — new / command / question / mixed. Tricky ones on purpose: orders that are new entries,
# labels, "wichtig", series, figures; commands without a command verb; questions without a question mark.
CORPUS = [
    ("Angebot für die Stadtwerke bis Freitag kalkulieren", "new"),
    ("termin: heute 14:35, Backup testen", "new"),
    ("erstelle einen Termin für Donnerstag 10 Uhr mit Jonas", "new"),
    ("aufgabe: Preisliste aktualisieren", "new"),
    ("Wichtig: Rechnung an Müller schicken", "new"),
    ("jeden Montag um 9 Teammeeting", "new"),
    ("Milch, Eier und zwei Packungen Kaffee kaufen", "new"),
    ("Idee: ein Newsletter für Bestandskunden mit Rabattcode", "new"),
    ("Ziel für dieses Jahr: 10 Kilo abnehmen", "new"),
    ("Zahnarzt am 3. Dezember um 8:30", "new"),
    ("Morgen Lisa anrufen wegen der Druckfreigabe", "new"),
    ("Wenn ich Herrn Kaya sehe, nach dem Schlüssel fragen", "new"),
    ("Notiz: die Druckerei braucht die Daten als PDF/X-4 mit 3 mm Beschnitt", "new"),
    ("Ich habe mir heute nochmal Gedanken gemacht, wie wir die Messe im Frühjahr planen, mit Standgröße, "
     "Personal und den Flyern, und ich glaube wir brauchen mindestens drei Leute am Stand", "new"),
    ("Beim Telefonat mit dem Vermieter kam raus, dass die Heizung im Januar getauscht wird und wir zwei Tage ohne "
     "Wärme sind", "new"),
    ("Nicht vergessen die Versicherung zu kündigen", "new"),
    ("Präsentation für den Kunden vorbereiten, Folien zu Umsatz und Ausblick", "new"),
    ("Geburtstag von Mama am 12. Januar", "new"),
    ("Website Relaunch Kickoff nächste Woche Dienstag", "new"),
    ("bis Ende des Monats die Steuererklärung machen", "new"),
    ("Paket bei der Post abholen", "new"),
    ("Buchtipp von Sarah: Die Kunst des klaren Denkens", "new"),
    ("In zwei Wochen den Reifenwechsel machen lassen", "new"),
    ("Flug nach Hamburg buchen für die Konferenz im März", "new"),
    ("Recherchiere, welche Förderprogramme es für Solaranlagen gibt", "new"),
    # commands — existing entries
    ("verschieb das Backup auf morgen", "command"),
    ("der Kickoff ist erledigt", "command"),
    ("Angebot Stadtwerke erledigt", "command"),
    ("lösche die Aufgabe Paket abholen", "command"),
    ("Zahnarzt auf Freitag", "command"),
    ("benenne Messe in Frühjahrsmesse um", "command"),
    ("Rechnung Müller erst nächste Woche", "command"),
    ("Teammeeting fällt diese Woche aus", "command"),
    ("setz die Priorität vom Angebot auf hoch", "command"),
    ("Milch hab ich gekauft", "command"),
    ("Paket abgeholt", "command"),
    ("das Treffen mit Jonas ist abgesagt", "command"),
    ("Steuererklärung kann weg", "command"),
    ("streich den Reifenwechsel", "command"),
    ("Präsentation ist fertig", "command"),
    ("mach das Teammeeting zweiwöchentlich", "command"),
    ("Flug gebucht", "command"),
    ("Kündigung der Versicherung hat sich erledigt", "command"),
    # questions
    ("Was steht heute an?", "question"),
    ("was steht morgen an", "question"),
    ("Wann ist der Zahnarzttermin", "question"),
    ("welche Aufgaben sind überfällig", "question"),
    ("zeig mir alle offenen Aufgaben", "question"),
    ("Habe ich diese Woche noch was mit Jonas", "question"),
    ("Woran arbeite ich gerade", "question"),
    ("gibt es noch offene Rechnungen", "question"),
    ("wie viele Aufgaben habe ich erledigt", "question"),
    ("Liste meine Termine für Freitag", "question"),
    # mixed
    ("Angebot ist erledigt, und neu: Rechnung an die Stadtwerke schreiben", "mixed"),
    ("Neuer Termin Freitag 10 Uhr und was steht sonst noch an?", "mixed"),
]


# Written after the rule, run once, not tuned on (E53): the honest number.
HELD_OUT = [
    ("Kostenvoranschlag für die neue Küche einholen", "new"),
    ("Freitag 15 Uhr Abstimmung mit dem Marketing", "new"),
    ("Brot und Butter", "new"),
    ("Vielleicht ein Podcast über Druckverfahren", "new"),
    ("Herrn Weber zurückrufen, er hat wegen der Lieferung angerufen", "new"),
    ("Am Wochenende die Fenster putzen", "new"),
    ("Merken: der WLAN-Schlüssel steht auf der Unterseite vom Router", "new"),
    ("Vertrag mit dem Stromanbieter läuft im Februar aus, vorher vergleichen", "new"),
    ("Bewerbung von Frau Klein durchsehen", "new"),
    ("Ab Januar jeden zweiten Mittwoch Jour fixe mit dem Vertrieb", "new"),
    ("Druckfreigabe ist raus", "command"),
    ("Herrn Weber hab ich erreicht", "command"),
    ("die Abstimmung mit dem Marketing ist auf Montag gerutscht", "command"),
    ("Fenster putzen hat sich erübrigt", "command"),
    ("Bewerbung Klein durch", "command"),
    ("der Jour fixe ist jetzt donnerstags", "command"),
    ("Brot nicht mehr nötig", "command"),
    ("Podcast-Idee verwerfen", "command"),
    ("bei der Küche das Datum auf den 5. ändern", "command"),
    ("Kostenvoranschlag ist da", "command"),
    ("Was muss ich bis Freitag noch machen", "question"),
    ("Hab ich morgen Termine", "question"),
    ("Brauche ich noch was vom Supermarkt", "question"),
    ("Wie lange ist die Bewerbung schon offen", "question"),
    ("offene Aufgaben für den Vertrieb", "question"),
]


def main() -> None:
    from guppi.services.route_rule import plainly_new

    wrong = [(text, kind) for text, kind in CORPUS if kind != "new" and plainly_new(text)]
    new = [text for text, kind in CORPUS if kind == "new"]
    skipped = sum(plainly_new(text) for text in new)
    print(f"new entries skipped past the router: {skipped}/{len(new)}")
    print(f"commands/questions/mixed taken for new (must be 0): {len(wrong)}/{len(CORPUS) - len(new)}")
    for text, kind in wrong:
        print(f"    WRONG {kind}: {text}")
    for text in new:
        if not plainly_new(text):
            print(f"    to router (new): {text}")
    held_new = [text for text, kind in HELD_OUT if kind == "new"]
    held_wrong = [(text, kind) for text, kind in HELD_OUT if kind != "new" and plainly_new(text)]
    print(f"HELD OUT  new skipped {sum(plainly_new(t) for t in held_new)}/{len(held_new)}  "
          f"taken for new (must be 0): {len(held_wrong)}/{len(HELD_OUT) - len(held_new)}")
    for text, kind in held_wrong:
        print(f"    WRONG {kind}: {text}")
    if len(sys.argv) > 1:
        db = sqlite3.connect(sys.argv[1])
        rows = db.execute(
            "select c.raw_text, c.context_items, m.summary_json from captures c join chat_messages m "
            "on m.capture_id = c.id where c.mode = 'CAPTURE' and c.status = 'DONE'"
        ).fetchall()
        import json

        hit = sum(1 for raw, context, _ in rows if not json.loads(context or "[]") and plainly_new(raw))
        changed = [json.loads(s or "{}") for raw, context, s in rows if plainly_new(raw)]
        risky = sum(1 for s in changed if s.get("applied") or s.get("answer") or s.get("query"))
        print(f"real captures that would skip the router: {hit}/{len(rows)}; of those, ones that changed or answered "
              f"something (would have been a misfire): {risky}")


if __name__ == "__main__":
    main()
