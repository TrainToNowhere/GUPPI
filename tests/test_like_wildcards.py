"""A search word is literal text: "_" and "%" are LIKE wildcards, and a keyword
like "a_b" found "axb" too (noted 2026-11-19, fixed with E83 when the Ask path's
keywords came back)."""

from guppi.db.models import ItemType
from guppi.pipeline import Pipeline
from guppi.services import agenda
from guppi.services import items as items_service
from conftest import FakeLlmClient


def test_the_ask_search_takes_an_underscore_literally():
    items_service.create(ItemType.NOTE, "config_file prüfen")
    items_service.create(ItemType.NOTE, "configXfile prüfen")
    assert [item.title for item in agenda.search(["config_file"])] == ["config_file prüfen"]


def test_the_ask_search_takes_a_percent_sign_literally():
    items_service.create(ItemType.NOTE, "Rabatt 50% verhandeln")
    items_service.create(ItemType.NOTE, "50 Stück bestellen")
    assert [item.title for item in agenda.search(["50%"])] == ["Rabatt 50% verhandeln"]


def test_a_tag_search_takes_an_underscore_literally():
    items_service.create(ItemType.NOTE, "a", tags=["dev_ops"])
    items_service.create(ItemType.NOTE, "b", tags=["devXops"])
    assert [item.title for item in agenda.search(["#dev_ops"])] == ["a"]


def test_the_command_search_takes_an_underscore_literally():
    items_service.create(ItemType.TASK, "config_file prüfen")
    items_service.create(ItemType.TASK, "configXfile prüfen")
    found = Pipeline(FakeLlmClient({}))._search_candidates(["config_file"])
    assert [item.title for item in found] == ["config_file prüfen"]
