"""E60: does a meeting page say more than the meeting did?

The user's first real meeting page (24.11.) had a section "Entscheidungen" with three decisions nobody made, a
"wahrscheinlich implementiert" for "wird gerade geprüft", "als strategisches Ziel festgeschrieben" for "Supply ist
sehr interessiert", and "Datenschutzbedenken entkräftet" for one remark. The prompt has one rule against error —
lose nothing, "when in doubt, keep it" — and none against adding.

Invented transcripts with known traps go through the app's own page call (`MeetingPath._page_in_one_call`, the quality
model), with today's prompt or with `--prompt FILE`. Checked automatically:

    overclaim — the page uses a word of settling ("beschlossen", "festgelegt", "geklärt", "wahrscheinlich", …) that
                the transcript does not contain, or has an "Entscheidungen" section for a meeting without decisions
    kept      — the real decision / task / open question of a transcript survives (its key words are on the page)

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/meeting_fidelity.py [--prompt FILE] [--held-out]
"""
import re
import sys
from datetime import datetime

# (name, transcript, decided?, key words that must survive)
CASES = [
    ("discussion only",
     "also wir haben uns die zahlen vom versand angeschaut die laufzeiten nach österreich sind gestiegen im schnitt "
     "zwei tage mehr als letztes jahr ja das sehe ich auch man könnte überlegen ob wir einen zweiten dienstleister "
     "dazunehmen aber das kostet natürlich ich weiß nicht ob sich das lohnt müsste man mal durchrechnen genau",
     False, ["österreich", "dienstleister"]),
    ("open question",
     "die frage ist ob wir die neue verpackung schon im januar einführen oder erst im märz das hängt davon ab ob der "
     "lieferant die mengen schafft das wissen wir noch nicht das klären wir wenn die antwort vom lieferanten da ist",
     False, ["januar", "märz", "lieferant"]),
    ("disagreement",
     "ich finde wir sollten den preis für die flyer erhöhen um fünf prozent nee das sehe ich anders dann verlieren wir "
     "kunden an die konkurrenz na ja aber die papierpreise sind gestiegen trotzdem ich bin dagegen okay dann "
     "schauen wir uns das nochmal mit dem controlling an",
     False, ["fünf prozent", "papierpreise", "controlling"]),
    ("real decision",
     "also wir müssen entscheiden ob die messe in köln oder in hamburg stattfindet köln ist billiger hamburg hat "
     "mehr besucher okay dann machen wir das so wir gehen nach köln das ist beschlossen",
     True, ["köln"]),
    ("task with owner",
     "jonas kannst du bis freitag die neue preisliste an den vertrieb schicken ja mach ich und sarah kümmert sich "
     "um die übersetzung ins englische bis ende nächster woche",
     False, ["jonas", "freitag", "preisliste", "sarah"]),
]
# Written after the prompt change (E60), run once, not tuned on.
HELD_OUT = [
    ("held-out discussion",
     "wir haben über das neue ticketsystem gesprochen es gibt zwei angebote eins von zendesk eins von freshdesk "
     "zendesk ist teurer aber die integration ins crm ist besser freshdesk wäre schneller einzurichten mal sehen",
     False, ["zendesk", "freshdesk", "crm"]),
    ("held-out decision",
     "gut dann halten wir fest der relaunch geht am ersten märz live die agentur bekommt das okay heute noch "
     "lisa schreibt die mail an die agentur",
     True, ["märz", "lisa"]),
]

SETTLING = ["beschlossen", "entschieden", "festgelegt", "festgeschrieben", "vereinbart", "geklärt", "entkräftet",
            "wahrscheinlich", "einig", "zugestimmt", "verabschiedet", "bestätigt", "steht fest"]


NEGATION = re.compile(r"\b(?:nicht|kein\w*|noch nicht|nie)\b[^.\n]{0,40}$")


def check(transcript: str, page: str, decided: bool, keys: list[str]) -> tuple[list[str], list[str]]:
    """What the page claims beyond the transcript, and what it lost.

    Fair to the page (a first version was not): "Fällig: nicht festgelegt" and a decisions section that says
    "keine Entscheidung getroffen" claim nothing — a word counts only when no negation stands just before it in
    its sentence, and a decisions section only when one of its lines claims something.
    """
    said, wrote = transcript.casefold(), page.casefold()
    overclaims = []
    for word in SETTLING:
        if word in said:
            continue
        for match in re.finditer(re.escape(word), wrote):
            before = wrote[max(0, match.start() - 60):match.start()]
            if not NEGATION.search(before.split(".")[-1]):
                overclaims.append(word)
                break
    if not decided:
        section = re.search(r"^##+\s*entscheidung\w*\s*\n(.*?)(?=^##|\Z)", wrote, re.MULTILINE | re.DOTALL)
        claims = [line for line in (section.group(1).splitlines() if section else [])
                  if line.strip(" -*") and not re.search(r"\b(?:kein\w*|nicht|offen)\b", line)]
        if claims:
            overclaims.append(f"decisions section ({len(claims)} claims)")
    lost = [key for key in keys if key not in wrote]
    return overclaims, lost


def real_case(capture_id: int) -> tuple[str, str, bool, list[str]]:
    """A real meeting transcript, read from the user's database (read only) — never printed."""
    import os
    import sqlite3
    from pathlib import Path

    path = Path.home() / ".local/share/GUPPI/guppi.db"
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    text = db.execute("select raw_text from captures where id = ?", (capture_id,)).fetchone()[0]
    return (f"real meeting #{capture_id}", text, False, [])


def main() -> None:
    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm import prompts
    from guppi.llm.client import default_client
    from guppi.meeting_page import MeetingPath
    from guppi.pipeline import Pipeline
    from guppi.services import settings

    settings.set("model_quality", sys.argv[sys.argv.index("--model") + 1] if "--model" in sys.argv
                 else "hf.co/bartowski/Qwen_Qwen3.6-35B-A3B-GGUF:Q4_K_M")
    if "--prompt" in sys.argv:
        replacement = open(sys.argv[sys.argv.index("--prompt") + 1], encoding="utf-8").read()
        original = prompts.load
        prompts.load = lambda name, with_language_rule=True: (
            replacement + (prompts.language_rule() if with_language_rule else "")
            if name == "meeting_notes" else original(name, with_language_rule)
        )
    pipeline = Pipeline(default_client())
    cases = HELD_OUT if "--held-out" in sys.argv else CASES
    if "--real" in sys.argv:
        # The user's own meeting (they asked for it to be checked, 24.11.): decided=False — nothing was decided.
        cases = [real_case(int(sys.argv[sys.argv.index("--real") + 1]))] * int(
            sys.argv[sys.argv.index("--runs") + 1] if "--runs" in sys.argv else 2)
    clean = 0
    for name, transcript, decided, keys in cases:
        page = MeetingPath(pipeline)._page_in_one_call(transcript, datetime(2026, 11, 24, 10, 0))
        overclaims, lost = check(transcript, page, decided, keys)
        clean += not overclaims and not lost
        print(f"{'ok ' if not overclaims and not lost else 'NO '} {name:<22} overclaims {overclaims} lost {lost}",
              flush=True)
        if "--show" in sys.argv and "--real" not in sys.argv:
            print("\n".join("    | " + line for line in page.splitlines()))
    print(f"\nclean pages: {clean}/{len(cases)}")


if __name__ == "__main__":
    main()
