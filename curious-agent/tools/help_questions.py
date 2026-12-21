#!/usr/bin/env python3
"""E78: which FAQ answers a question in the Ask mode gets (guppi/services/app_help.py) — no model involved.

Written before the matching rule: questions about the app with the FAQ entry that answers them, and questions about
the user's own entries that must get no FAQ entry at all. The held-out set is only run once the rule is settled.

    .venv/bin/python curious-agent/tools/help_questions.py [--held-out]
"""
import sys

sys.path.insert(0, ".")

HELP = [
    ("Wie lege ich eine wiederkehrende Aufgabe an?", "entries.recurring"),
    ("Wie kann ich ein Meeting aufnehmen?", "ai.meeting"),
    ("Wo stelle ich die Sprache um?", "settings.language"),
    ("Wie mache ich ein Backup?", "data.backup"),
    ("Was bedeutet tg/s?", "stats.speed"),
    ("Wie kann ich etwas diktieren?", "start.voice"),
    ("How do I tick off an entry?", "entries.status"),
    ("Where is the save button?", "settings.save"),
    ("Kann ich Jira anbinden?", "data.atlassian"),
    ("Wie funktioniert die Einkaufsliste?", "entries.shopping"),
    ("Wie archiviere ich einen Plan?", "planning.planbar"),
    ("Warum sind die Antworten so langsam?", "models.slow"),
]
OWN = [
    "Was steht morgen an?",
    "Was habe ich heute erfasst?",
    "Wo ist der Ersatzschlüssel?",
    "Welche Aufgaben sind noch offen?",
    "Was habe ich mit #kunde?",
    "Wann ist der Termin mit Weber?",
    "Was ist nächste Woche fällig?",
    "Welche Größe haben die Filter der Kaffeemaschine?",
    "Wie heißt der Ansprechpartner bei den Stadtwerken?",
    "Was wurde im Meeting zum Budget entschieden?",
]
HELD_HELP = [
    ("Wie verschiebe ich einen Eintrag in eine andere Kategorie?", "entries.move"),
    ("Wie bekomme ich eine Erinnerung vor einem Termin?", "planning.reminders"),
    ("Was macht der Router?", "models.roles"),
    ("How do I subscribe to my Outlook calendar?", "data.calendar"),
    ("Kann ich eine Erfassung rückgängig machen?", "start.undo"),
    ("Wie sehe ich, was die KI kostet?", "stats.costs"),
]
HELD_OWN = [
    "Was ist diese Woche noch offen?",
    "Wann habe ich den Zahnarzt?",
    "Was weiß ich über das Projekt Website?",
    "Wie viel kostet das Angebot von Müller?",
    "Wo liegt die Rechnung vom Januar?",
]


def main():
    from guppi.services import app_help

    held = "--held-out" in sys.argv
    help_set, own_set = (HELD_HELP, HELD_OWN) if held else (HELP, OWN)
    first = found = 0
    for question, key in help_set:
        keys = [entry.key for entry in app_help.relevant(question)]
        first += bool(keys) and keys[0] == key
        found += key in keys
        print(f"{'ok ' if key in keys else 'MISS'} {question:<58} want {key:<20} got {keys}")
    noise = 0
    for question in own_set:
        keys = [entry.key for entry in app_help.relevant(question)]
        noise += bool(keys)
        print(f"{'NOISE' if keys else 'ok   '} {question:<58} got {keys}")
    print(f"help questions: {found}/{len(help_set)} found ({first} first); own questions with FAQ: {noise}/{len(own_set)}")


if __name__ == "__main__":
    main()
