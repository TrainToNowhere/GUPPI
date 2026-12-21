"""A shopping list made from an entry: one shopping item per ingredient (GUPPI entry 1435, E100).

In the chat the user asked three times for "eine Einkaufsliste für das Spaghetti Bolognese Rezept" and got one
shopping item "Zutaten für Spaghetti Bolognese". The ingredients stand in the recipe's notes; the app reads them
itself — no model.
"""

from conftest import FakeLlmClient

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureStatus, ChatMessage, ItemType
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import shopping_from

BOLOGNESE = """## Zutaten

- 500 g **gemischtes Hackfleisch** (halb Rind, halb Schwein)
- 400 g Spaghetti
* 1 EL Tomatenmark
1. 1 Lorbeerblatt

## Zubereitung

- Zwiebeln würfeln
"""


def test_the_list_under_the_ingredients_heading_is_read():
    assert shopping_from.ingredients(BOLOGNESE) == [
        "500 g gemischtes Hackfleisch (halb Rind, halb Schwein)",
        "400 g Spaghetti",
        "1 EL Tomatenmark",
        "1 Lorbeerblatt",
    ]


def test_an_ingredients_line_is_split_at_its_commas_not_inside_brackets():
    notes = "Zutaten: Quinoa, Paprika, Feta (oder Schafskäse, mild), Dill.\nZubereitung: kochen."
    assert shopping_from.ingredients(notes) == ["Quinoa", "Paprika", "Feta (oder Schafskäse, mild)", "Dill"]


def test_a_note_without_ingredients_has_none():
    assert shopping_from.ingredients("Ein Gedanke über Pasta.") == []
    assert shopping_from.ingredients(None) == []


def _run(text: str, context: list[int] | None = None):
    from guppi.db.models import CaptureMode

    snapshot = capture_service.context_snapshot(context or [], CaptureMode.CAPTURE)
    capture = capture_service.enqueue(text, context_items=snapshot)
    client = FakeLlmClient({})  # any model call fails the test
    assert worker.process_one(client) is True
    with session() as s:
        row = s.get(Capture, capture.id)
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        return row.status, message.summary_json


def test_a_named_recipe_becomes_one_shopping_item_per_ingredient():
    items_service.create(ItemType.NOTE, "Spaghetti Bolognese", notes=BOLOGNESE, category="Rezepte")

    status, summary = _run("lege eine einkaufsliste für das Spaghetti Bolognese Rezept an")

    assert status == CaptureStatus.DONE
    titles = [entry["title"] for entry in summary["created"]]
    # Articles, no amounts (task 1849).
    assert titles == ["Gemischtes Hackfleisch (halb Rind, halb Schwein)", "Spaghetti", "Tomatenmark", "Lorbeerblatt"]
    made = [items_service.get(entry["id"]) for entry in summary["created"]]
    assert {item.type for item in made} == {ItemType.SHOPPING_ITEM}
    assert {item.category for item in made} == {"Spaghetti Bolognese"}  # a list named after the recipe
    assert "4" in summary["answer"] and "Spaghetti Bolognese" in summary["answer"]


def test_an_attached_recipe_is_the_one_meant():
    recipe = items_service.create(ItemType.NOTE, "Omas Sonntagsbraten", notes="Zutaten: Rinderbraten, Zwiebeln")

    status, summary = _run("mach daraus eine Einkaufsliste", context=[recipe.id])

    assert [entry["title"] for entry in summary["created"]] == ["Rinderbraten", "Zwiebeln"]


def test_a_recipe_without_ingredients_says_so_and_creates_nothing():
    items_service.create(ItemType.NOTE, "Spaghetti Bolognese", notes="Wie bei Mama.")

    status, summary = _run("Einkaufsliste für Spaghetti Bolognese")

    assert summary["created"] == []
    assert "Spaghetti Bolognese" in summary["answer"]


def test_undo_takes_the_whole_list_away():
    items_service.create(ItemType.NOTE, "Spaghetti Bolognese", notes=BOLOGNESE)
    _run("Einkaufsliste für Spaghetti Bolognese")
    with session() as s:
        message = s.query(ChatMessage).order_by(ChatMessage.id.desc()).first()
        message_id, created = message.id, [entry["id"] for entry in message.summary_json["created"]]

    assert capture_service.undo(message_id) is True
    assert all(items_service.get(item_id) is None for item_id in created)


def test_a_polite_question_with_a_verb_of_making_is_an_order():
    """The user's own try in Ask mode: "kannst du eine einkaufsliste … anlegen?"."""
    assert shopping_from.parse_request("kannst du eine einkaufsliste für das Spaghetti Bolognese Rezept anlegen?")
    assert not shopping_from.parse_request("Ist die Kürbissuppe noch auf der Einkaufsliste?")


def test_a_note_named_after_a_shopping_list_can_still_be_renamed():
    """E110: the title carries the request word itself. "… umbenennen" is a change of that note,
    not an order for its ingredients — it goes on to the capture pipeline."""
    items_service.create(ItemType.NOTE, "Einkaufsliste Baumarkt", notes="- Schrauben")

    assert shopping_from.find_recipe("Die Notiz Einkaufsliste Baumarkt in Baumarkt-Liste umbenennen", []) is None


def test_such_a_note_is_still_found_when_the_list_is_asked_for_beside_it():
    note = items_service.create(ItemType.NOTE, "Einkaufsliste Baumarkt", notes="## Zutaten\n- Schrauben")

    found = shopping_from.find_recipe("erstelle eine Einkaufsliste aus Einkaufsliste Baumarkt", [])

    assert found is not None and found.id == note.id


def test_an_ingredient_named_twice_is_one_article():
    items_service.create(ItemType.NOTE, "Waffeln", notes="Zutaten: 1 EL Butter, 200 g Mehl, 30 g Butter")

    _, summary = _run("Einkaufsliste für Waffeln")

    assert [entry["title"] for entry in summary["created"]] == ["Butter", "Mehl"]
    assert "2" in summary["answer"]


def test_a_recipe_is_told_from_a_prescription():
    assert shopping_from.from_recipe("Zutaten für Waffeln kaufen: 200 g Mehl")
    assert shopping_from.from_recipe("Einkaufsliste aus dem Waffelrezept: 200 g Mehl")
    assert not shopping_from.from_recipe("Rezept beim Arzt holen und 2 Packungen Ibuprofen kaufen")
    assert not shopping_from.from_recipe("2 Packungen Milch kaufen")
