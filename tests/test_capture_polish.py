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

from mindunload.db.models import ItemType
from mindunload.llm.schemas import ParsedItem, ParsedItems, RouterResult
from mindunload.pipeline import Pipeline, lost_numbers
from mindunload.services import items as items_service


def _route():
    return RouterResult(new_items=True, commands=False, question=False)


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
            "router": [_route()],
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair": [
                _items(ParsedItem(type="TASK", title="Rechnung 4488 prüfen", notes="Frau Zander"))
            ],
        }
    )

    Pipeline(client).process("Rechnung 4488 mit Frau Zander prüfen")

    features = [feature for feature, _ in client.calls]
    assert features == ["router", "parse_items", "parse_items_repair"]
    repair_message = next(user for feature, user in client.calls if feature == "parse_items_repair")
    assert "4488" in repair_message
    assert "every figure of the input has to stand in them" in repair_message


def test_the_repair_keeps_the_language_clean_instead_of_asking_for_a_copy():
    """The retry must not turn the notes back into the transcript."""
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair": [
                _items(ParsedItem(type="TASK", title="Rechnung 4488 prüfen"))
            ],
        }
    )

    Pipeline(client).process("Rechnung 4488 prüfen")

    repair_message = next(user for feature, user in client.calls if feature == "parse_items_repair")
    assert "smoother" in repair_message


def test_no_repair_when_nothing_is_missing():
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [
                _items(ParsedItem(type="TASK", title="Rechnung 4488 prüfen", notes="bis 17. April"))
            ],
        }
    )

    Pipeline(client).process("Rechnung 4488 bis 17. April prüfen")

    assert [feature for feature, _ in client.calls] == ["router", "parse_items"]


def test_a_date_that_became_a_due_date_counts_as_kept():
    """The 17th of April ends up in due_date, not in the notes — the figure is
    there, so the retry would be wasted."""
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [
                _items(
                    ParsedItem(type="TASK", title="Rechnung prüfen", due_date="2026-04-17")
                )
            ],
        }
    )

    Pipeline(client).process("Rechnung bis 17. April prüfen")

    assert [feature for feature, _ in client.calls] == ["router", "parse_items"]


def test_a_second_failure_is_not_retried_forever():
    """A model that drops the figure twice will drop it a third time; a capture
    that is wrong beats a capture that never arrives."""
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
            "parse_items_repair": [_items(ParsedItem(type="TASK", title="Rechnung prüfen"))],
        }
    )

    Pipeline(client).process("Rechnung 4488 prüfen")

    assert [feature for feature, _ in client.calls] == [
        "router",
        "parse_items",
        "parse_items_repair",
    ]
    assert items_service.list_active(ItemType.TASK)  # the capture still landed
