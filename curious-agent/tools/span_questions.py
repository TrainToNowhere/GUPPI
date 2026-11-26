"""E80: does the open-task lookup leave questions with a time span to the Ask path?

"What is due this week?" was answered by `tasklist` (no model) with the whole open
list, December included. A question that names a span belongs to the Ask path,
which reads the period. Written before the rule: DEV to design it, HELD_OUT run
once afterwards.

Usage: .venv/bin/python curious-agent/tools/span_questions.py [--held-out]
Invented sentences only; no user data.
"""

import sys

from guppi.services import tasklist

# (sentence, True = the lookup takes it, False = it goes on to Ask)
DEV = [
    ("What is due this week?", False),
    ("What's due today?", False),
    ("Which tasks are open for tomorrow?", False),
    ("Welche Aufgaben sind diese Woche offen?", False),
    ("Zeig mir meine Aufgaben für morgen", False),
    ("offene Aufgaben bis Freitag", False),
    ("Was steht heute noch an?", False),
    ("Welche Aufgaben sind offen?", True),
    ("What is still open?", True),
    ("offene Aufgaben zu GUPPI", True),
    ("Zeig mir alle offenen Aufgaben", True),
    ("my tasks", True),
    ("Was steht noch an?", True),
    ("Welche Aufgaben zum Wochenbericht sind offen?", True),
]

HELD_OUT = [
    ("What is left for next week?", False),
    ("Meine Aufgaben am Montag?", False),
    ("todo-liste für übermorgen", False),
    ("Welche Aufgaben sind am Wochenende offen?", False),
    ("Welche offenen Aufgaben gibt es zum Umzug?", True),
    ("task list", True),
    ("Was ist noch offen bei den Stadtwerken?", True),
    ("Welche Aufgaben zum Montagsmeeting sind offen?", True),
]


def main() -> None:
    cases = HELD_OUT if "--held-out" in sys.argv else DEV
    right = 0
    for sentence, lookup in cases:
        got = tasklist.parse_request(sentence) is not None
        right += got == lookup
        if got != lookup:
            print(f"wrong: {sentence!r} lookup={got}, wanted {lookup}")
    print(f"{right}/{len(cases)} right")


if __name__ == "__main__":
    main()
