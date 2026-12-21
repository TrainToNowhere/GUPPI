"""Capturing polishes the language and keeps the content.

A dictation arrives as it was spoken — "also ähm das angebot muss bis freitag raus
ja und dann…" — and what gets stored should read like something written down.
Smoothing is what the prompt asks for; *not changing the content* is what this
file checks, because that is the part a language model gets wrong quietly.

Numbers are the checkable half of "content": they are what a smoothed sentence
loses first ("8 %" becomes "some discount") and what nobody notices missing until
a page from last month says nothing. So they are counted, and a figure that
disappeared goes back to the model once.
"""

from __future__ import annotations

from datetime import datetime

import pytest
from conftest import FakeLlmClient

from guppi.db.models import ItemType
from guppi.llm.schemas import ParsedCommands, ParsedItem, ParsedItems
from guppi.pipeline import Pipeline, lost_numbers
from guppi.services import items as items_service


def _items(*items: ParsedItem) -> ParsedItems:
    return ParsedItems(items=list(items))


# --- which numbers went missing ------------------------------------------


@pytest.mark.parametrize(
    "raw,output",
    [
        ("Budget 40.000 €", "Budget bleibt bei 40.000 €"),
        ("Rabatt 8 % ab 01.11.", "Rabatt 8 % ab dem 1. November (2026-11-01)"),
        ("Rechnung 4488 prüfen", "Die Rechnung wird geprüft"),
    ],
)
def test_a_number_is_found_however_it_is_written(raw, output):
    """A smoothed sentence may write a date or a figure differently; the same
    figure written differently is not a lost figure."""
    expected = ["4488"] if "4488" in raw else []

    assert lost_numbers(raw, output) == expected


def test_a_figure_that_is_gone_is_reported():
    assert lost_numbers("Rechnung 4488 bis 17. April", "Die Rechnung wird geprüft") == ["4488", "17"]


def test_text_without_numbers_has_nothing_to_lose():
    assert lost_numbers("Angebot rausschicken", "Angebot für Stadtwerke abgeben") == []


# --- the repair round ----------------------------------------------------


def test_a_lost_number_goes_back_to_the_model_once():
    client = FakeLlmClient(
        {
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair_numbers": [
                _items(ParsedItem(type="TASK", title="Rechnung 4488 prüfen", notes="Frau Zander"))
            ],
        }
    )

    Pipeline(client).process("Rechnung 4488 mit Frau Zander prüfen")

    features = [feature for feature, _ in client.calls]
    assert features == ["parse_items", "parse_items_repair_numbers"]
    repair_message = next(user for feature, user in client.calls if feature == "parse_items_repair_numbers")
    assert "4488" in repair_message
    assert "every figure of the input has to stand in them" in repair_message


def test_the_repair_keeps_the_language_clean_instead_of_asking_for_a_copy():
    """The retry must not turn the notes back into the transcript."""
    client = FakeLlmClient(
        {
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair_numbers": [
                _items(ParsedItem(type="TASK", title="Rechnung 4488 prüfen"))
            ],
        }
    )

    Pipeline(client).process("Rechnung 4488 prüfen")

    repair_message = next(user for feature, user in client.calls if feature == "parse_items_repair_numbers")
    assert "smoother" in repair_message


def test_no_repair_when_nothing_is_missing():
    client = FakeLlmClient(
        {
            "parse_items": [
                _items(ParsedItem(type="TASK", title="Rechnung 4488 prüfen", notes="bis 17. April"))
            ],
        }
    )

    Pipeline(client).process("Rechnung 4488 bis 17. April prüfen")

    assert [feature for feature, _ in client.calls] == ["parse_items"]


def test_a_date_that_became_a_due_date_counts_as_kept():
    """The 17th of April ends up in due_date, not in the notes — the figure is
    there, so the retry would be wasted."""
    client = FakeLlmClient(
        {
            "parse_items": [
                _items(
                    ParsedItem(type="TASK", title="Rechnung prüfen", due_date="2026-04-17")
                )
            ],
        }
    )

    Pipeline(client).process("Rechnung bis 17. April prüfen", now=datetime(2026, 4, 1))

    assert [feature for feature, _ in client.calls] == ["parse_items"]


def test_a_second_failure_is_not_retried_forever():
    """A model that drops the figure twice will drop it a third time; a capture
    that is wrong beats a capture that never arrives."""
    client = FakeLlmClient(
        {
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair_numbers": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
        }
    )

    Pipeline(client).process("Rechnung 4488 prüfen")

    assert [feature for feature, _ in client.calls] == [
        "parse_items",
        "parse_items_repair_numbers",
    ]
    assert items_service.list_active(ItemType.TASK)  # the capture still landed


# --- what the second failure leaves behind ---------------------------------
#
# Measured on the author's machine (2026-11-23): the log names a failed repair
# 25 times against at most 42 repair rounds, at 2-4 minutes each. A figure the
# model dropped twice is put back by the app, like a lost URL: the sentence it
# stood in goes into the notes verbatim.


def _twice_dropped(*items: ParsedItem) -> FakeLlmClient:
    return FakeLlmClient(
        {"parse_items": [_items(*items)], "parse_items_repair_numbers": [_items(*items)]}
    )


def test_a_figure_dropped_twice_is_put_back_with_its_sentence():
    client = _twice_dropped(ParsedItem(type="TASK", title="Rechnung prüfen", notes="Bitte prüfen."))

    Pipeline(client).process("Rechnung prüfen. Der Betrag ist 4488 Euro, fällig bald.")

    notes = items_service.list_active(ItemType.TASK)[0].notes
    assert notes.startswith("Bitte prüfen.")
    assert "Der Betrag ist 4488 Euro, fällig bald." in notes


def test_the_sentence_goes_to_the_entry_it_is_about():
    client = _twice_dropped(
        ParsedItem(type="TASK", title="Angebot Stadtwerke kalkulieren"),
        ParsedItem(type="SHOPPING_ITEM", title="Druckerpapier kaufen"),
    )

    Pipeline(client).process("Angebot Stadtwerke kalkulieren, Rabatt 8 %. Druckerpapier kaufen.")

    offer = items_service.list_active(ItemType.TASK)[0]
    paper = items_service.list_active(ItemType.SHOPPING_ITEM)[0]
    assert "8 %" in (offer.notes or "")
    assert "8 %" not in (paper.notes or "")


def test_a_sentence_with_several_lost_figures_stands_once():
    client = _twice_dropped(ParsedItem(type="TASK", title="Budget planen"))

    Pipeline(client).process("Budget planen: 40.000 für Hardware und 12.500 für Lizenzen.")

    notes = items_service.list_active(ItemType.TASK)[0].notes
    assert notes.count("40.000 für Hardware") == 1
    assert "12.500" in notes


def test_a_decimal_point_does_not_cut_the_sentence():
    client = _twice_dropped(ParsedItem(type="TASK", title="Messwert notieren"))

    Pipeline(client).process("Messwert notieren: der Druck lag bei 3.5 bar")

    assert "der Druck lag bei 3.5 bar" in items_service.list_active(ItemType.TASK)[0].notes


def test_a_repaired_figure_needs_nothing_put_back():
    client = FakeLlmClient(
        {
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair_numbers": [_items(ParsedItem(type="TASK", title="Rechnung prüfen", notes="Betrag 4488 €"))],
        }
    )

    Pipeline(client).process("Rechnung prüfen, Betrag 4488 Euro")

    assert items_service.list_active(ItemType.TASK)[0].notes == "Betrag 4488 €"


def test_a_long_dictated_sentence_is_cut_to_the_words_around_the_figure():
    filler = " ".join(["und dann noch etwas"] * 10)
    client = _twice_dropped(ParsedItem(type="TASK", title="Rechnung prüfen"))

    Pipeline(client).process(f"Rechnung prüfen {filler} der Betrag ist 4488 Euro {filler} ende")

    notes = items_service.list_active(ItemType.TASK)[0].notes
    assert "der Betrag ist 4488 Euro" in notes
    assert notes.startswith("> …") and notes.endswith("…")
    assert len(notes) < 200


def test_the_log_says_per_model_whether_the_number_repair_worked(caplog):
    import logging

    caplog.set_level(logging.INFO, logger="guppi.pipeline")
    _twice_dropped_client = _twice_dropped(ParsedItem(type="TASK", title="Rechnung prüfen"))
    Pipeline(_twice_dropped_client).process("Rechnung prüfen, Betrag 4488 Euro")

    assert "number repair failed (model " in caplog.text
    assert "1 of 1 still missing" in caplog.text

    caplog.clear()
    client = FakeLlmClient(
        {
            "parse_items": [_items(ParsedItem(type="TASK", title="Angebot"))],
            "parse_items_repair_numbers": [_items(ParsedItem(type="TASK", title="Angebot", notes="Rabatt 8 %"))],
        }
    )
    Pipeline(client).process("Angebot mit Rabatt 8 Prozent")

    assert "number repair succeeded (model " in caplog.text


def test_the_decision_is_logged(caplog):
    """One line per capture says what was decided and by which call — the
    ground truth for checking the decision later (journals E9, E55)."""
    import logging

    caplog.set_level(logging.INFO, logger="guppi.pipeline")
    client = FakeLlmClient({"parse_items": [_items(ParsedItem(type="TASK", title="X"))]})

    Pipeline(client).process("X erledigen")

    assert "parse decided items=1 changes_existing=False asks_question=False (model " in caplog.text


def test_the_log_admits_figures_it_could_not_put_back(caplog):
    """Review 2026-11-23: with no entry to put them in, the figures stay lost —
    and the log must say so instead of claiming a recovery."""
    import logging

    caplog.set_level(logging.INFO, logger="guppi.pipeline")
    client = FakeLlmClient(
        {
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair_numbers": [_items()],
        }
    )

    Pipeline(client).process("Rechnung prüfen, Betrag 4488 Euro")

    assert "could not put back 1 figure(s)" in caplog.text


# --- the chat says *when* it understood (found by using the app, 2026-11-23) --
# The entry bubbles showed only a title and the capture time — next to
# "Kickoff Stadtwerke" the 15:54 of the capture read like the meeting's time.


def test_the_summary_records_when_an_entry_is_due():
    client = FakeLlmClient(
        {
            "parse_items": [_items(
                ParsedItem(type="APPOINTMENT", title="Kickoff", due_date="2026-11-26", due_time="15:00"),
                ParsedItem(type="TASK", title="Angebot kalkulieren"),
            )],
        }
    )

    created = Pipeline(client).process("Kickoff Donnerstag 15 Uhr, Angebot kalkulieren",
                                       now=datetime(2026, 11, 23, 15, 54))["created"]

    assert created[0]["due_at"] == "2026-11-26T15:00"
    assert created[1]["due_at"] is None


def test_the_when_stays_on_the_desktop():
    """The summary travels to the Android app as text; the new field must not
    change what goes over the wire."""
    import json

    from guppi.db.models import Capture, CaptureMode, ChatMessage
    from guppi.services import mail_sync

    summary = {"created": [{"id": 1, "type": "TASK", "title": "X", "due_at": "2026-11-26T15:00",
                            "end_at": "2026-11-26T18:00", "all_day": False}]}
    capture = Capture(raw_text="x", sync_id="s", mode=CaptureMode.CAPTURE, created_at=datetime(2026, 11, 23))
    wire = mail_sync.payload(capture, ChatMessage(summary_json=summary), "me")

    assert json.loads(wire["summary"])["created"] == [{"id": 1, "type": "TASK", "title": "X"}]


# --- "vorher" points at the appointment of the same sentence ----------------
# Found by using the app (2026-11-23): "Kickoff Stadtwerke am Donnerstag um 15
# Uhr, vorher noch das Angebot kalkulieren" gave the task no date at all.


def _before_client(*items: ParsedItem) -> FakeLlmClient:
    return FakeLlmClient({"parse_items": [_items(*items)]})


NOW = datetime(2026, 11, 23, 15, 54)


def test_vorher_gives_the_task_the_appointments_moment():
    client = _before_client(
        ParsedItem(type="APPOINTMENT", title="Kickoff Stadtwerke", due_date="2026-11-26", due_time="15:00"),
        ParsedItem(type="TASK", title="Angebot kalkulieren"),
    )

    Pipeline(client).process("Kickoff Stadtwerke am Donnerstag um 15 Uhr, vorher noch das Angebot kalkulieren",
                             now=NOW)

    task = items_service.list_active(ItemType.TASK)[0]
    assert task.due_at == datetime(2026, 11, 26, 15, 0)


@pytest.mark.parametrize("word", ["davor", "bis dahin", "before that"])
def test_other_ways_of_saying_before(word):
    client = _before_client(
        ParsedItem(type="APPOINTMENT", title="Termin", due_date="2026-11-26", due_time="09:00"),
        ParsedItem(type="TASK", title="Unterlagen drucken"),
    )

    Pipeline(client).process(f"Termin Donnerstag 9 Uhr, {word} Unterlagen drucken", now=NOW)

    assert items_service.list_active(ItemType.TASK)[0].due_at == datetime(2026, 11, 26, 9, 0)


def test_without_a_before_word_the_task_stays_undated():
    client = _before_client(
        ParsedItem(type="APPOINTMENT", title="Kickoff", due_date="2026-11-26", due_time="15:00"),
        ParsedItem(type="TASK", title="Angebot kalkulieren"),
    )

    Pipeline(client).process("Kickoff am Donnerstag um 15 Uhr und Angebot kalkulieren", now=NOW)

    assert items_service.list_active(ItemType.TASK)[0].due_at is None


def test_two_appointments_leave_it_open_which_one_is_meant():
    client = _before_client(
        ParsedItem(type="APPOINTMENT", title="A", due_date="2026-11-26", due_time="15:00"),
        ParsedItem(type="APPOINTMENT", title="B", due_date="2026-11-27", due_time="10:00"),
        ParsedItem(type="TASK", title="Folien bauen"),
    )

    Pipeline(client).process("A am Donnerstag 15 Uhr, B Freitag 10 Uhr, vorher Folien bauen", now=NOW)

    assert items_service.list_active(ItemType.TASK)[0].due_at is None


def test_a_task_with_its_own_date_keeps_it():
    client = _before_client(
        ParsedItem(type="APPOINTMENT", title="Kickoff", due_date="2026-11-26", due_time="15:00"),
        ParsedItem(type="TASK", title="Angebot", due_date="2026-11-25"),
    )

    Pipeline(client).process("Kickoff Donnerstag 15 Uhr, vorher bis Mittwoch das Angebot", now=NOW)

    assert items_service.list_active(ItemType.TASK)[0].due_at.date().isoformat() == "2026-11-25"


# --- a list of things to buy is a list (found by using the app, 2026-11-23) --


def _shop(title: str, **fields) -> list[str]:
    client = FakeLlmClient(
        {"parse_items": [_items(ParsedItem(type="SHOPPING_ITEM", title=title, **fields))]}
    )
    Pipeline(client).process(title, now=NOW)
    return sorted(item.title for item in items_service.list_active(ItemType.SHOPPING_ITEM))


def test_an_enumeration_becomes_one_item_each():
    assert _shop("Milch, Eier und Brot kaufen") == ["Brot", "Eier", "Milch"]


@pytest.mark.parametrize("title", ["Buy coffee, butter, and apples", "Kaffee, Butter, und Äpfel kaufen"])
def test_a_comma_before_the_last_and_splits_like_the_and(title):
    """Seen while taking the README screenshots (E78): "Also buy coffee, butter and apples" came back as "Buy coffee",
    "Butter" and "And apples" — the model wrote a comma before "and", and the leading verb stayed on."""
    assert _shop(title) in (["Apples", "Butter", "Coffee"], ["Butter", "Kaffee", "Äpfel"])


@pytest.mark.parametrize("title", ["Milch und Eier besorgen", "Milch; Eier", "milk and eggs"])
def test_other_enumerations_are_split_too(title):
    assert len(_shop(title)) == 2


@pytest.mark.parametrize(
    "title",
    [
        "Geschenk für Anna und Tom",  # one present for two people
        "Farbe für den Flur kaufen",  # one thing
        "Rotwein und Käse für den Abend mit Freunden",  # "für" binds both
        "Brot kaufen",  # nothing to split
    ],
)
def test_what_is_one_thing_stays_one_thing(title):
    assert len(_shop(title)) == 1


def test_split_items_keep_the_list_but_not_the_whole_lists_tags():
    """Seen in the topic landscape (2026-11-23): "Kaffee, Butter und Äpfel"
    split into three items that all carried "getreide, milchprodukte, obst" —
    coffee tagged as fruit. Which tag belongs to which part is unknown, so the
    parts get their tags from their own title, like any entry without tags."""
    client = FakeLlmClient(
        {"parse_items": [_items(
            ParsedItem(type="SHOPPING_ITEM", title="Kaffee und Äpfel kaufen", tags=["getränke", "obst"])
        )]}
    )

    summary = Pipeline(client).process("Kaffee und Äpfel kaufen", now=NOW)

    rows = {item.title: item for item in items_service.list_active(ItemType.SHOPPING_ITEM)}
    assert len(summary["created"]) == 2
    assert "obst" not in rows["Kaffee"].tags
    assert rows["Kaffee"].tags and rows["Äpfel"].tags
    assert len({item.category for item in rows.values()}) == 1


# --- review 2026-11-23: "vorher" anchors its own clause, lists split only at list commas


def test_vorher_anchors_only_the_entry_of_its_own_clause():
    client = _before_client(
        ParsedItem(type="APPOINTMENT", title="Kickoff", due_date="2026-11-26", due_time="15:00"),
        ParsedItem(type="TASK", title="Angebot kalkulieren"),
        ParsedItem(type="TASK", title="Steuererklärung machen"),
        ParsedItem(type="SHOPPING_ITEM", title="Milch"),
    )

    Pipeline(client).process("Kickoff am Donnerstag um 15 Uhr, vorher Angebot kalkulieren. "
                             "Außerdem Steuererklärung machen und Milch kaufen.", now=NOW)

    due = {item.title: item.due_at for kind in (ItemType.TASK, ItemType.SHOPPING_ITEM)
           for item in items_service.list_active(kind)}
    assert due["Angebot kalkulieren"] == datetime(2026, 11, 26, 15, 0)
    assert due["Steuererklärung machen"] is None
    assert due["Milch"] is None


# "&" no longer separates at all: "Milch & Eier" stays one item — the price of
# keeping "Ben & Jerry's" whole (review 2026-11-23).
@pytest.mark.parametrize("title", ["1,5 Liter Milch kaufen", "Ben & Jerry's Eis kaufen", "Milch & Eier"])
def test_a_decimal_comma_or_a_brand_is_no_list(title):
    assert len(_shop(title)) == 1


def test_only_the_first_part_keeps_the_notes():
    client = FakeLlmClient({"parse_items": [_items(
        ParsedItem(type="SHOPPING_ITEM", title="Milch und Eier kaufen", notes="beim Bio-Laden")
    )]})

    Pipeline(client).process("Milch und Eier kaufen, beim Bio-Laden", now=NOW)

    notes = {item.title: item.notes for item in items_service.list_active(ItemType.SHOPPING_ITEM)}
    assert notes == {"Milch": "beim Bio-Laden", "Eier": None}


def test_the_figures_of_a_command_are_no_lost_figures():
    """Without a router the parse call sees commands too: "auf 10 Uhr" creates no
    entry, and its 10 belongs to the command — no repair round (journal E55)."""
    client = FakeLlmClient({"parse_items": [ParsedItems(items=[], changes_existing=True)], "parse_commands": [
        ParsedCommands(commands=[])]})

    Pipeline(client).process("Verschieb den Zahnarzt auf 10 Uhr")

    assert [feature for feature, _ in client.calls] == ["parse_items", "parse_commands"]


def test_ingredients_taken_over_by_the_model_lose_their_amounts_and_nothing_puts_them_back():
    """Task 1849: articles, no amounts — and the number repair does not take the dropped ones for lost."""
    text = "Zutaten auf die Einkaufsliste: 1 EL Tomatenmark, 30g Butter"
    client = FakeLlmClient({"parse_items": [_items(
        ParsedItem(type="SHOPPING_ITEM", title="1 EL Tomatenmark"),
        ParsedItem(type="SHOPPING_ITEM", title="30g Butter"),
    )]})
    Pipeline(client).process(text, now=NOW)
    made = items_service.list_active(ItemType.SHOPPING_ITEM)
    assert sorted(item.title for item in made) == ["Butter", "Tomatenmark"]
    assert not any(item.notes for item in made)


def test_an_amount_said_without_a_recipe_stays():
    assert _shop("2 Packungen Milch kaufen") == ["2 Packungen Milch kaufen"]
