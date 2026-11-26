"""A short report of a state ticks off the one entry it names (journal E56).

"Präsentation ist fertig", "Flug gebucht", "Paket abgeholt": measured through
the real pipeline, 0 of 8 such reports ticked anything off — five became a new
entry, three vanished without a word. The rule: a short sentence with a
participle or a state word, whose other words name exactly one open entry.
"""

from __future__ import annotations

import pytest
from conftest import FakeLlmClient

from guppi.db.models import ItemType
from guppi.llm.schemas import ParsedItem, ParsedItems
from guppi.pipeline import Pipeline, reports_a_state
from guppi.services import items as items_service


@pytest.mark.parametrize(
    "text",
    ["Präsentation ist fertig", "Flug gebucht", "Kostenvoranschlag ist da", "Bewerbung Klein durch",
     "Druckfreigabe ist raus", "Herrn Weber hab ich erreicht", "Paket abgeholt", "Unterlagen eingereicht",
     "Datei hochgeladen", "Termin storniert"],
)
def test_these_report_a_state(text):
    assert reports_a_state(text)


@pytest.mark.parametrize(
    "text",
    [
        "Paket abholen",  # an order, not a state
        "Flug nach Berlin buchen",
        "Gedanken zum Angebot",  # a noun starting with ge-, capitalised
        "gegen Mittag Lisa anrufen",  # a preposition starting with ge-
        "Neue Präsentation für die Messe vorbereiten und die Folien zu Umsatz und Ausblick",  # too long
        # Found by an outside attack on the rule (E56):
        "Flug nie gebucht",  # negation
        "Paket noch nicht abgeholt",
        "Paket wird abgeholt",  # not yet
        "Paket abgeholt?",  # a question
        "Hab ich den Kaffee gekauft",
        "Jonas bestellt Papier",  # present tense between nouns
        "Lisa repariert Drucker",
    ],
)
def test_these_do_not(text):
    assert not reports_a_state(text)


def _run(text, parsed_items, *open_titles):
    ids = {title: items_service.create(ItemType.TASK, title).id for title in open_titles}
    client = FakeLlmClient({"parse_items": [ParsedItems(items=parsed_items)]})
    summary = Pipeline(client).process(text)
    return summary, {title: items_service.get(item_id).done for title, item_id in ids.items()}


def test_the_one_named_entry_is_ticked_off_and_no_twin_is_kept():
    summary, done = _run(
        "Präsentation ist fertig", [ParsedItem(type="TASK", title="Präsentation fertig")],
        "Präsentation für den Kunden vorbereiten", "Rechnung Müller schreiben",
    )

    assert done == {"Präsentation für den Kunden vorbereiten": True, "Rechnung Müller schreiben": False}
    assert summary["created"] == []
    assert summary["applied"][0]["action"] == "COMPLETE"
    assert summary["applied"][0]["reason"] == "„Präsentation für den Kunden vorbereiten“ abgehakt."


def test_a_report_the_model_dropped_still_ticks_off():
    """Measured: "Paket abgeholt" came back with no entry and no flag — it vanished."""
    summary, done = _run("Paket abgeholt", [], "Paket bei der Post abholen")

    assert done == {"Paket bei der Post abholen": True}
    assert len(summary["applied"]) == 1


def test_two_candidates_are_not_guessed():
    summary, done = _run(
        "Präsentation fertig", [ParsedItem(type="TASK", title="Präsentation fertigstellen")],
        "Präsentation für den Vertrieb", "Präsentation für die Messe",
    )

    assert not any(done.values())
    assert [entry["title"] for entry in summary["created"]] == ["Präsentation fertigstellen"]


def test_an_order_that_looks_like_an_open_entry_stays_new():
    summary, done = _run("Paket abholen", [ParsedItem(type="TASK", title="Paket abholen")], "Paket bei der Post abholen")

    assert not any(done.values())
    assert [entry["title"] for entry in summary["created"]] == ["Paket abholen"]


def test_a_word_the_entry_does_not_have_is_no_match():
    """"Flug Berlin gebucht" names a word the open "Flug nach Hamburg buchen" lacks."""
    summary, done = _run("Flug Berlin gebucht", [], "Flug nach Hamburg buchen")

    assert not any(done.values())


def test_a_word_names_a_title_word_only_as_itself_its_inflection_or_its_compound():
    """Outside attack (E56): five equal letters were too loose — "Rechner" named "Rechnungen"."""
    summary, done = _run("Rechner gekauft", [], "Rechnungen prüfen")
    assert not any(done.values())

    summary, done = _run("Pakete geliefert", [], "Paket liefern")
    assert all(done.values())


def test_a_tick_off_leaves_a_line_in_the_log(caplog):
    """Counts only — whether the rule fires in real use is E56's open question."""
    import logging

    caplog.set_level(logging.INFO, logger="guppi.pipeline")
    _run("Paket abgeholt", [], "Paket bei der Post abholen")

    assert "state report ticked off 1 entry (2 words)" in caplog.text
    assert "Paket" not in caplog.text


@pytest.mark.parametrize(
    "word, title_word, names",
    [
        # Two compounds that share only their first part are two things: the
        # head of a German compound is its last part (E83 bench on colibri:
        # "Steuerberater erst im Januar anrufen" moved "Steuererklärung abgeben").
        ("steuerberater", "steuererklärung", False),
        ("kundentermin", "kundenliste", False),
        # Still one thing: the word is the first part ("Reifen" / "Reifenwechsel"),
        # or the two differ only in their last letters ("bestellen" / "Bestellung").
        ("reifen", "reifenwechsel", True),
        ("bestellen", "bestellung", True),
        ("präsentation", "präsentationen", True),
        ("bericht", "quartalsbericht", True),
    ],
)
def test_six_equal_letters_name_a_word_only_if_the_rest_is_an_ending(word, title_word, names):
    from guppi.pipeline import _names

    assert _names(word, title_word) is names
