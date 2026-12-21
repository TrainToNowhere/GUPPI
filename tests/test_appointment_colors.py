"""A colour per appointment category, assigned by the app (#1520, #1727).

The user, 2026-12-03: the colour belongs to the category (Urlaub, Freizeit, Arbeit,
Arzt), not to each appointment; a fixed palette; a stripe at the left of the
calendar row. The user, 2026-12-09 (#1727): no choice in the settings — every
category gets its colour by itself. A colour, once given, stays with its category.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from guppi.services import settings, taxonomy
from guppi.web import settings_schema
from guppi.web.app import create_app


def _color_fields() -> list[dict]:
    fields = [field for group in settings_schema.build()["groups"] for field in group["fields"]]
    return [field for field in fields if field["key"].startswith(taxonomy.COLOR_KEY_PREFIX)]


def test_every_appointment_category_has_its_own_colour():
    colors = taxonomy.appointment_colors()

    assert list(colors) == taxonomy.categories(taxonomy.APPOINTMENT)
    assert list(colors.values()) == list(taxonomy.APPOINTMENT_PALETTE[: len(colors)])


def test_a_new_category_gets_the_first_colour_not_taken():
    taxonomy.appointment_colors()
    taxonomy.add_category("Sport", taxonomy.APPOINTMENT)

    assert taxonomy.appointment_colors()["Sport"] == taxonomy.APPOINTMENT_PALETTE[4]


def test_deleting_a_category_moves_no_other_colour():
    before = taxonomy.appointment_colors()
    taxonomy.delete_category("Freizeit", taxonomy.APPOINTMENT)
    taxonomy.add_category("Sport", taxonomy.APPOINTMENT)

    after = taxonomy.appointment_colors()

    assert {name: after[name] for name in ("Urlaub", "Arbeit", "Arzt")} == {
        name: before[name] for name in ("Urlaub", "Arbeit", "Arzt")
    }
    assert after["Sport"] == before["Freizeit"]  # the freed colour is the first free one again


def test_a_colour_chosen_in_the_old_settings_is_kept():
    settings.set(taxonomy.COLOR_KEY_PREFIX + "arbeit", "pink")

    colors = taxonomy.appointment_colors()

    assert colors["Arbeit"] == "pink"
    assert len(set(colors.values())) == len(colors)  # the others take free colours around it


def test_more_categories_than_colours_reuse_the_palette():
    for index in range(len(taxonomy.APPOINTMENT_PALETTE)):
        taxonomy.add_category(f"Extra {index}", taxonomy.APPOINTMENT)

    colors = taxonomy.appointment_colors()

    assert len(colors) == len(taxonomy.categories(taxonomy.APPOINTMENT))
    assert set(colors.values()) <= set(taxonomy.APPOINTMENT_PALETTE)


def test_the_settings_offer_no_colour_choice():
    assert _color_fields() == []


def test_a_colour_cannot_be_set_from_outside():
    with pytest.raises(ValueError):
        settings_schema.save(taxonomy.COLOR_KEY_PREFIX + "arbeit", "blue")


def test_the_colours_are_served_with_the_lists():
    client = TestClient(create_app())
    assert client.get("/api/categories").json()["appointment_colors"] == taxonomy.appointment_colors()
