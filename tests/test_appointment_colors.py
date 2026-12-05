"""A colour per appointment category (#1520): set in the settings, served with the lists.

The user, 2026-12-03: the colour belongs to the category (Urlaub, Freizeit, Arbeit,
Arzt), not to each appointment; a fixed palette; a stripe at the left of the
calendar row. A category without a colour shows no stripe.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from guppi.services import taxonomy
from guppi.web import settings_schema
from guppi.web.app import create_app


def _color_fields() -> list[dict]:
    fields = [field for group in settings_schema.build()["groups"] for field in group["fields"]]
    return [field for field in fields if field["key"].startswith(taxonomy.COLOR_KEY_PREFIX)]


def test_no_category_has_a_colour_until_one_is_chosen():
    assert taxonomy.appointment_colors() == {}


def test_a_chosen_colour_is_kept_per_category():
    settings_schema.save(taxonomy.COLOR_KEY_PREFIX + "arbeit", "blue")
    assert taxonomy.appointment_colors() == {"Arbeit": "blue"}


def test_an_empty_choice_takes_the_colour_away():
    settings_schema.save(taxonomy.COLOR_KEY_PREFIX + "arbeit", "blue")
    settings_schema.save(taxonomy.COLOR_KEY_PREFIX + "arbeit", "")
    assert taxonomy.appointment_colors() == {}


@pytest.mark.parametrize(
    ("key", "value"),
    [("arbeit", "chartreuse"), ("stadtwerke", "blue"), ("gesundheit", "blue")],  # Gesundheit: an entry category only
)
def test_a_colour_off_the_palette_or_for_no_appointment_category_is_refused(key, value):
    with pytest.raises(ValueError):
        settings_schema.save(taxonomy.COLOR_KEY_PREFIX + key, value)


def test_the_settings_offer_one_choice_per_appointment_category_from_the_palette():
    fields = _color_fields()
    assert [field["key"] for field in fields] == [
        taxonomy.COLOR_KEY_PREFIX + taxonomy.slug(name) for name in taxonomy.categories(taxonomy.APPOINTMENT)
    ]
    assert all(field["kind"] == "select" for field in fields)
    assert [option["value"] for option in fields[0]["options"]] == ["", *taxonomy.APPOINTMENT_PALETTE]


def test_a_colour_follows_its_category_whatever_its_spelling():
    taxonomy.add_category("Sport", taxonomy.APPOINTMENT)
    settings_schema.save(taxonomy.COLOR_KEY_PREFIX + "sport", "green")
    assert taxonomy.appointment_colors()["Sport"] == "green"


def test_the_colours_are_served_with_the_lists():
    client = TestClient(create_app())
    settings_schema.save(taxonomy.COLOR_KEY_PREFIX + "arzt", "red")
    assert client.get("/api/categories").json()["appointment_colors"] == {"Arzt": "red"}


def test_saving_over_http_refuses_a_colour_off_the_palette():
    client = TestClient(create_app())
    answer = client.patch("/api/settings", json={"key": taxonomy.COLOR_KEY_PREFIX + "arzt", "value": "#ff0000"})
    assert answer.status_code == 400
