"""A long dictation that is plainly new skips the router (journal E53).

The router is 30 % of a capture's wait, and on real data it said "new" every
time. The rule may only ever say "plainly new"; each test below that expects
False is a sentence that must keep reaching the router.
"""

from __future__ import annotations

import pytest
from conftest import FakeLlmClient

from guppi.db.models import ItemType
from guppi.llm.schemas import ParsedItem, ParsedItems, RouterResult
from guppi.pipeline import Pipeline
from guppi.services import items as items_service
from guppi.services.route_rule import MIN_WORDS, plainly_new

LONG = (
    "Ich habe mir heute nochmal Gedanken gemacht, wie wir die Messe im Frühjahr planen, "
    "mit Standgröße, Personal und den Flyern"
)


def test_a_long_dictation_is_plainly_new():
    assert len(LONG.split()) >= MIN_WORDS
    assert plainly_new(LONG)


@pytest.mark.parametrize(
    "text",
    [
        # Short sentences go to the router whatever they say: commands and
        # questions are short, and no word list knows every way to say "done"
        # ("Druckfreigabe ist raus", "Bewerbung Klein durch" — held-out misses).
        "Druckfreigabe ist raus",
        "Angebot für die Stadtwerke bis Freitag kalkulieren",
        # Long, but with a question mark or a question opening.
        LONG + "?",
        "Was steht diese Woche noch alles an, ich habe das Gefühl dass ich etwas vergessen habe",
        # Long, but reporting something done, gone or moved.
        "Das Angebot für die Stadtwerke ist erledigt, und neu ist eine Rechnung an Müller zu schreiben",
        "Die Abstimmung mit dem Marketing wegen der neuen Flyer und Plakate ist leider auf Montag gerutscht",
        "Die Rechnung für Müller und die Mahnung für die Stadtwerke machen wir dann erst nächste Woche",
        "Den Reifenwechsel und die Inspektion beim Autohaus brauchen wir in diesem Jahr doch nicht mehr",
        "Die Milch und die Eier und das Brot für das Frühstück am Sonntag hab ich schon gekauft",
    ],
)
def test_what_might_be_a_command_or_a_question_goes_to_the_router(text):
    assert not plainly_new(text)


def _parsed():
    return ParsedItems(items=[ParsedItem(type="NOTE", title="Frühjahrsmesse planen", notes=LONG)])


def test_the_pipeline_asks_no_router_for_a_plainly_new_dictation():
    client = FakeLlmClient({"parse_items": [_parsed()]})

    summary = Pipeline(client).process(LONG)

    assert [feature for feature, _ in client.calls] == ["parse_items"]
    assert [entry["title"] for entry in summary["created"]] == ["Frühjahrsmesse planen"]


def test_attached_entries_always_go_to_the_router():
    """With an entry attached, "the same thing, but on Friday" is about that entry."""
    attached = items_service.create(ItemType.TASK, "Messe planen")
    client = FakeLlmClient({
        "router": [RouterResult(new_items=True, commands=False, question=False)],
        "parse_items": [_parsed()],
    })

    Pipeline(client).process(LONG, context=[attached])

    assert client.calls[0][0] == "router"


def test_a_short_capture_still_asks_the_router():
    client = FakeLlmClient({
        "router": [RouterResult(new_items=True, commands=False, question=False)],
        "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="Paket abholen")])],
    })

    Pipeline(client).process("Paket bei der Post abholen")

    assert client.calls[0][0] == "router"
