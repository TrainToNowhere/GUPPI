"""Capturing keeps every link of the input.

A smoothed note may rewrite a sentence, but a URL has no smoother form: the model
either copies it or drops it, and it drops it often ("siehe Bild" instead of the
address). Unlike a number, a lost URL needs no second model call to come back —
the address is known, so the app appends it to the notes itself.
"""

from __future__ import annotations

from conftest import FakeLlmClient

from guppi.db.models import ItemType
from guppi.llm.schemas import ParsedItem, ParsedItems, RouterResult
from guppi.pipeline import Pipeline, lost_urls
from guppi.services import items as items_service


def _route():
    return RouterResult(new_items=True, commands=False, question=False)


def _items(*items: ParsedItem) -> ParsedItems:
    return ParsedItems(items=list(items))


def test_a_url_the_output_lacks_is_reported():
    raw = "Schau dir https://example.com/bild.png an"

    assert lost_urls(raw, "Bild ansehen") == ["https://example.com/bild.png"]


def test_a_kept_url_is_not_reported_however_it_is_wrapped():
    raw = "Logo: https://example.com/logo.png"

    assert lost_urls(raw, "Logo ![](https://example.com/logo.png)") == []


def test_trailing_punctuation_is_not_part_of_the_url():
    raw = "Siehe https://example.com/a.png, und (https://example.com/b)."

    assert lost_urls(raw, "") == ["https://example.com/a.png", "https://example.com/b"]


def test_a_closing_bracket_that_belongs_to_the_url_stays():
    raw = "https://de.wikipedia.org/wiki/Bonn_(Begriffsklärung)"

    assert lost_urls(raw, "") == ["https://de.wikipedia.org/wiki/Bonn_(Begriffsklärung)"]


def test_the_same_url_twice_is_reported_once():
    raw = "https://example.com/x https://example.com/x"

    assert lost_urls(raw, "") == ["https://example.com/x"]


def test_a_lost_url_is_appended_to_the_notes_without_another_model_call():
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_items(ParsedItem(type="NOTE", title="Neues Logo", notes="Entwurf vom Kunden"))],
        }
    )

    Pipeline(client).process("Neues Logo vom Kunden: https://example.com/logo.png")

    assert [feature for feature, _ in client.calls] == ["router", "parse_items"]
    [note] = items_service.list_active(ItemType.NOTE)
    assert note.notes == "Entwurf vom Kunden\n\nhttps://example.com/logo.png"


def test_digits_inside_a_url_do_not_trigger_the_number_repair():
    """The URL is restored before the numbers are counted, so the 2048 in the
    address is present and no repair round is spent on it."""
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [_items(ParsedItem(type="NOTE", title="Foto"))],
        }
    )

    Pipeline(client).process("Foto https://example.com/2048/foto.jpg")

    assert [feature for feature, _ in client.calls] == ["router", "parse_items"]
    [note] = items_service.list_active(ItemType.NOTE)
    assert note.notes == "https://example.com/2048/foto.jpg"


def test_with_several_entries_the_url_goes_to_the_first():
    client = FakeLlmClient(
        {
            "router": [_route()],
            "parse_items": [
                _items(
                    ParsedItem(type="TASK", title="Logo prüfen"),
                    ParsedItem(type="TASK", title="Kunde anrufen"),
                )
            ],
        }
    )

    Pipeline(client).process("Logo prüfen https://example.com/logo.png und Kunde anrufen")

    by_title = {item.title: item for item in items_service.list_active(ItemType.TASK)}
    assert by_title["Logo prüfen"].notes == "https://example.com/logo.png"
    assert not by_title["Kunde anrufen"].notes
