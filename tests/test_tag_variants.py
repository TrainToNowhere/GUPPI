"""services/tag_variants.py: spellings of one tag found, merged and folded from then on."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from guppi.db.engine import session
from guppi.db.models import Item, ItemType
from guppi.services import items as items_service
from guppi.services import tag_variants, taxonomy
from guppi.web.app import create_app


def entry(*tags: str, archived: bool = False) -> Item:
    item = items_service.create(ItemType.TASK, "x", tags=list(tags))
    if archived:
        items_service.archive(item.id)
    return item


def tags_of(item: Item) -> list[str]:
    with session() as s:
        return list(s.get(Item, item.id).tags)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("kunde", "kunden"),
        ("meeting", "meetings"),
        ("email", "e-mail"),
        ("rechnung", "rechnungen"),
        ("idee", "ideen"),
        ("termin", "termine"),
        ("angebot", "angebote"),
    ],
)
def test_spellings_of_one_word_are_related(a, b):
    assert tag_variants.related(a, b)
    assert tag_variants.related(b, a)


@pytest.mark.parametrize(("a", "b"), [("ki", "kis"), ("rag", "rage"), ("post", "pest"), ("bau", "bauen")])
def test_short_or_different_words_stay_apart(a, b):
    assert not tag_variants.related(a, b)


def test_groups_name_the_most_used_spelling_as_target():
    entry("kunde")
    entry("kunde", "angebot")
    entry("kunden")
    entry("angebot")

    groups = tag_variants.groups()

    assert groups == [{"target": "kunde", "count": 2, "variants": [{"tag": "kunden", "count": 1}]}]


def test_a_tie_goes_to_the_shorter_spelling():
    entry("meetings")
    entry("meeting")

    assert tag_variants.groups()[0]["target"] == "meeting"


def test_the_placeholder_is_never_a_variant():
    entry("unsortiert")
    entry("unsortierte")

    assert tag_variants.groups() == []


def test_merge_rewrites_every_entry_including_the_archive():
    keep = entry("kunde", "angebot")
    plural = entry("Kunden", "rechnung")
    both = entry("kunde", "kunden")
    gone = entry("kunden", archived=True)

    changed = tag_variants.merge("kunde", ["kunden"])

    assert changed == 3
    assert tags_of(keep) == ["kunde", "angebot"]
    assert tags_of(plural) == ["kunde", "rechnung"]
    assert tags_of(both) == ["kunde"]
    assert tags_of(gone) == ["kunde"]
    assert tag_variants.groups() == []


def test_a_merge_is_remembered_for_new_captures():
    entry("kunde")
    entry("kunden")
    tag_variants.merge("kunde", ["kunden"])

    assert taxonomy.ensure_tags("Anruf", ["Kunden", "budget"]) == ["kunde", "budget"]


def test_merging_into_a_variant_of_itself_is_refused():
    with pytest.raises(ValueError):
        tag_variants.merge("kunde", ["kunde"])
    with pytest.raises(ValueError):
        tag_variants.merge("", ["kunden"])
    with pytest.raises(ValueError):
        tag_variants.merge("kunde", [])


def test_a_later_merge_back_replaces_the_alias():
    entry("kunde")
    entry("kunden")
    tag_variants.merge("kunde", ["kunden"])
    tag_variants.merge("kunden", ["kunde"])

    assert taxonomy.ensure_tags("Anruf", ["kunde"]) == ["kunden"]


def test_the_api_lists_and_merges():
    entry("kunde")
    entry("kunde")
    entry("kunden")
    client = TestClient(create_app())

    stats = client.get("/api/stats", params={"period": "7d"}).json()
    assert stats["topics"]["variants"][0]["target"] == "kunde"

    response = client.post("/api/tags/merge", json={"target": "kunde", "variants": ["kunden"]})
    assert response.status_code == 200
    assert response.json() == {"changed": 1}

    assert client.post("/api/tags/merge", json={"target": "kunde", "variants": []}).status_code == 400


def test_a_merge_is_no_activity_on_the_entries():
    """Review 2026-11-23: rewriting a spelling is tidying, not work — it must
    not wake a topic that fell asleep."""
    from datetime import datetime

    old = datetime(2026, 9, 1, 8, 0)
    item = entry("kunden")
    entry("kunde")
    entry("kunde")
    with session() as s:
        s.get(Item, item.id).updated_at = old

    tag_variants.merge("kunde", ["kunden"])

    with session() as s:
        row = s.get(Item, item.id)
        assert row.tags == ["kunde"] and row.updated_at == old


# --- the remembered spellings are visible and can be forgotten --------------


def test_the_aliases_are_listed_with_their_target():
    entry("kunde")
    entry("kunden")
    entry("meeting")
    entry("meetings")
    tag_variants.merge("kunde", ["kunden"])
    tag_variants.merge("meeting", ["meetings"])

    assert tag_variants.alias_list() == [
        {"variant": "kunden", "target": "kunde"},
        {"variant": "meetings", "target": "meeting"},
    ]


def test_forgetting_an_alias_stops_the_folding_and_leaves_the_entries():
    entry("kunde")
    entry("kunden")
    tag_variants.merge("kunde", ["kunden"])

    assert tag_variants.forget("kunden") is True
    assert taxonomy.ensure_tags("Anruf", ["Kunden"]) == ["kunden"]
    assert tag_variants.forget("kunden") is False


def test_the_api_lists_and_forgets_aliases():
    entry("kunde")
    entry("kunden")
    tag_variants.merge("kunde", ["kunden"])
    client = TestClient(create_app())

    stats = client.get("/api/stats", params={"period": "7d"}).json()
    assert stats["topics"]["aliases"] == [{"variant": "kunden", "target": "kunde"}]

    assert client.delete("/api/tags/aliases/kunden").json() == {"forgotten": True}
    assert client.delete("/api/tags/aliases/kunden").status_code == 404


def test_remembering_again_restores_only_the_alias():
    """Review 2026-11-23: the undo of "forget" must not rewrite entries — a
    merge would put the slug in place of a capitalised target."""
    keep = entry("Kunde", "kunden")
    entry("Kunde")
    tag_variants.merge("Kunde", ["kunden"])
    tag_variants.forget("kunden")
    with session() as s:
        s.get(Item, keep.id).tags = ["Kunde", "kunden"]

    tag_variants.remember("kunden", "kunde")

    assert tags_of(keep) == ["Kunde", "kunden"]
    assert tag_variants.alias_list() == [{"variant": "kunden", "target": "kunde"}]


def test_the_api_remembers_an_alias():
    client = TestClient(create_app())

    assert client.post("/api/tags/aliases", json={"variant": "kunden", "target": "kunde"}).json() == {"ok": True}
    assert client.post("/api/tags/aliases", json={"variant": "kunde", "target": "kunde"}).status_code == 400


# --- declining a suggestion (GUPPI entry 1411, E97) -------------------------


def test_a_declined_group_is_no_longer_offered():
    entry("post")
    entry("posten")
    entry("kunde")
    entry("kunden")

    tag_variants.decline(["post", "posten"])

    assert [group["target"] for group in tag_variants.groups()] == ["kunde"]


def test_declining_changes_no_entry():
    a = entry("post")
    b = entry("posten")

    tag_variants.decline(["posten", "post"])

    assert tags_of(a) == ["post"] and tags_of(b) == ["posten"]
    assert tag_variants.aliases() == {}


def test_a_new_spelling_brings_the_group_back():
    """Declined was "post" and "posten"; "posts" is news — the user decides again."""
    entry("post")
    entry("posten")
    tag_variants.decline(["post", "posten"])
    entry("posts")

    [group] = tag_variants.groups()
    assert {group["target"], *(v["tag"] for v in group["variants"])} == {"post", "posten", "posts"}


def test_a_decline_can_be_taken_back():
    entry("post")
    entry("posten")
    tag_variants.decline(["post", "posten"])

    assert tag_variants.undecline(["posten", "post"]) is True
    assert len(tag_variants.groups()) == 1
    assert tag_variants.undecline(["post", "posten"]) is False


def test_the_api_declines_and_takes_it_back():
    entry("post")
    entry("posten")
    client = TestClient(create_app())

    assert client.post("/api/tags/variants/decline", json={"tags": ["post", "posten"]}).status_code == 200
    assert client.get("/api/stats", params={"period": "7d"}).json()["topics"]["variants"] == []
    assert client.post("/api/tags/variants/undecline", json={"tags": ["post", "posten"]}).status_code == 200
    assert len(client.get("/api/stats", params={"period": "7d"}).json()["topics"]["variants"]) == 1
    assert client.post("/api/tags/variants/decline", json={"tags": ["post"]}).status_code == 400
