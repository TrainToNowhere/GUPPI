"""A type the model made up is read as the app's own (E102).

On the user's screen captures of recipes colibri wrote `"type": "REZEPT"`; the validation failed, and the repair
round sent the whole conversation again — 3300 prompt tokens became 6700, the size at which colibri moves to the
CPU (the user's observation), 36 s became 86 s. 17 of 39 parse calls on colibri since 2026-11-25 had that round.
"""

import pytest

from guppi.llm.schemas import ParsedItem, ParsedItems, parsed_items_schema


@pytest.mark.parametrize(
    "written, read",
    [
        ("NOTE", "NOTE"),
        ("note", "NOTE"),
        (" Task ", "TASK"),
        ("AUFGABE", "TASK"),
        ("TODO", "TASK"),
        ("IDEE", "IDEA"),
        ("ZIEL", "GOAL"),
        ("TERMIN", "APPOINTMENT"),
        ("EVENT", "APPOINTMENT"),
        ("EINKAUF", "SHOPPING_ITEM"),
        ("SHOPPING", "SHOPPING_ITEM"),
        ("NOTIZ", "NOTE"),
        ("WIKI", "NOTE"),
        # A kind of content is a note: what the user captured is kept, not lost to a repair round.
        ("REZEPT", "NOTE"),
        ("RECIPE", "NOTE"),
        ("MEETING", "NOTE"),
    ],
)
def test_a_made_up_type_is_read_as_one_of_the_app(written, read):
    assert ParsedItem(type=written, title="x").type == read


def test_the_runtime_schema_repairs_it_too():
    schema = parsed_items_schema(["Rezepte"])
    parsed = schema.model_validate_json('{"items": [{"type": "REZEPT", "title": "Pasta", "category": "Rezepte"}]}')
    assert parsed.items[0].type == "NOTE"


def test_a_missing_type_still_fails():
    with pytest.raises(Exception):
        ParsedItems.model_validate_json('{"items": [{"title": "Pasta"}]}')
