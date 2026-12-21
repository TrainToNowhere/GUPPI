"""What the shopping list knows about itself (task 1742): articles bought often
and open items that are the same thing under another name.

Both are read-only aggregates; merging is a suggestion the user confirms.
"""

from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from guppi.db.models import ItemType
from guppi.services import items as items_service
from guppi.services import shopping
from guppi.web.app import create_app


def bought(title, when, category="Einkauf"):
    item = items_service.create(ItemType.SHOPPING_ITEM, title, category=category)
    items_service.update(item.id, done=True, done_at=when)
    return item


def test_core_drops_a_leading_amount_and_unit():
    assert shopping.core("250 g Butter") == "butter"
    assert shopping.core("Butter") == "butter"
    assert shopping.core("250g Butter") == "butter"
    assert shopping.core("1,5 Liter Milch") == "milch"
    assert shopping.core("2 Zwiebeln") == "zwiebeln"
    assert shopping.core("400 g Spaghetti") == "spaghetti"
    assert shopping.core("Toilettenpapier") == "toilettenpapier"


def test_frequent_counts_only_the_last_two_months():
    now = datetime(2026, 12, 12, 12, 0)
    bought("Butter", now - timedelta(days=1))
    bought("250 g Butter", now - timedelta(days=20))
    bought("Milch", now - timedelta(days=2))
    bought("Kaffee", now - timedelta(days=90))
    bought("Kaffee", now - timedelta(days=1))

    by_core = {entry["core"]: entry for entry in shopping.frequent(now=now)}
    assert by_core["butter"]["count"] == 2
    assert by_core["butter"]["title"] == "Butter"  # the cleanest name wins
    assert "milch" not in by_core  # once is not "often"
    assert "kaffee" not in by_core  # the one in the window is alone


def test_an_article_already_on_the_list_is_no_suggestion():
    now = datetime(2026, 12, 12, 12, 0)
    bought("Butter", now - timedelta(days=1))
    bought("250 g Butter", now - timedelta(days=2))
    items_service.create(ItemType.SHOPPING_ITEM, "Butter", category="Einkauf")  # open again

    assert shopping.frequent(now=now) == []


def test_duplicates_are_open_items_of_one_list_with_the_same_core():
    items_service.create(ItemType.SHOPPING_ITEM, "250 g Butter", category="Einkauf")
    items_service.create(ItemType.SHOPPING_ITEM, "Butter", category="Einkauf")
    items_service.create(ItemType.SHOPPING_ITEM, "Butter", category="Backen")  # another list
    items_service.create(ItemType.SHOPPING_ITEM, "Milch", category="Einkauf")

    groups = shopping.duplicates()
    assert len(groups) == 1
    assert groups[0]["core"] == "butter"
    assert [item["title"] for item in groups[0]["items"]] == ["Butter", "250 g Butter"]  # cleanest first


def test_a_done_duplicate_is_no_suggestion():
    one = items_service.create(ItemType.SHOPPING_ITEM, "Butter", category="Einkauf")
    items_service.create(ItemType.SHOPPING_ITEM, "250 g Butter", category="Einkauf")
    items_service.set_done(one.id, True)

    assert shopping.duplicates() == []


def test_the_insights_endpoint_returns_both_lists():
    now = datetime.now()
    bought("Butter", now - timedelta(days=1))
    bought("250 g Butter", now - timedelta(days=2))
    items_service.create(ItemType.SHOPPING_ITEM, "Milch", category="Einkauf")
    items_service.create(ItemType.SHOPPING_ITEM, "1 l Milch", category="Einkauf")

    data = TestClient(create_app()).get("/api/shopping/insights").json()
    assert [entry["core"] for entry in data["frequent"]] == ["butter"]
    assert data["frequent"][0]["title"] == "Butter"
    assert data["duplicates"][0]["core"] == "milch"


@pytest.mark.parametrize(("line", "name"), [
    ("1 EL Tomatenmark", "Tomatenmark"),  # the user's own two (task 1849)
    ("30g Butter", "Butter"),
    ("500 g gemischtes Hackfleisch (halb Rind, halb Schwein)", "Gemischtes Hackfleisch (halb Rind, halb Schwein)"),
    ("1 Lorbeerblatt", "Lorbeerblatt"),
    ("1/2 Bund Petersilie", "Petersilie"),
    ("½ TL Salz", "Salz"),
    ("1 ½ Tassen Mehl", "Mehl"),
    ("2-3 Zwiebeln", "Zwiebeln"),
    ("2 x 400 g Tomaten", "Tomaten"),
    ("ca. 200 ml Sahne", "Sahne"),
    ("2 gehäufte EL Zucker", "Zucker"),
    ("1 Dose (400 g) Kichererbsen", "Kichererbsen"),
    ("Butter (30 g)", "Butter"),
    ("Mehl: 200 g", "Mehl"),
    ("etwas Olivenöl", "Olivenöl"),
    ("eine Prise Zimt", "Zimt"),
    ("2 Gläser Rotkohl", "Rotkohl"),
    ("Salz und Pfeffer", "Salz und Pfeffer"),
    ("7Up", "7Up"),  # a name, not an amount
    ("Glasnudeln", "Glasnudeln"),
    ("2 Elstar-Äpfel", "Elstar-Äpfel"),
    ("500 g", "500 g"),  # nothing but an amount stays readable
])
def test_an_article_is_a_recipe_line_without_its_amount(line, name):
    assert shopping.article(line) == name


def test_a_hidden_article_is_not_suggested_until_it_is_put_back():
    """Task 1848: the X on a suggestion."""
    now = datetime.now()
    for title in ("Butter", "Milch"):
        bought(title, now - timedelta(days=1))
        bought(title, now - timedelta(days=2))
    client = TestClient(create_app())
    cores = lambda: [entry["core"] for entry in client.get("/api/shopping/insights").json()["frequent"]]

    assert client.post("/api/shopping/frequent/hidden", json={"core": "butter"}).status_code == 200
    assert cores() == ["milch"]
    client.post("/api/shopping/frequent/hidden", json={"core": "butter", "hidden": False})
    assert cores() == ["butter", "milch"]
    assert client.post("/api/shopping/frequent/hidden", json={"core": ""}).status_code == 422
