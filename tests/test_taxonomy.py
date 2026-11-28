"""Tags and categories every captured entry carries.

Two promises: no entry without a category, and one tag per topic it is about —
never zero. They carry the whole organizer: the question mode filters by them,
a meeting page is only findable by what it covers, and the lists lose their
shape when half the entries have neither.

The model does most of it. What it forgets is filled in here, and the spelling
it invents is normalised onto what is already in use — in the app, because
showing the model the list of existing tags made it pick from the list instead
of describing the entry (measured: "Zahnarzt" → category "Stadtwerke").
"""

from __future__ import annotations

from datetime import datetime

import pytest
from conftest import FakeLlmClient

from guppi.db.engine import session
from guppi.db.models import ChatMessage, Item, ItemType
from guppi.llm.schemas import MeetingMeta, ParsedItem, ParsedItems, RouterResult
from guppi.pipeline import Pipeline
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import meeting as meeting_service
from guppi.services import settings
from guppi.services import taxonomy


def _created(text: str) -> Item:
    """Run one capture through the pipeline and return the entry it made."""
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=False, question=False)],
            "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title=text)])],
        }
    )
    Pipeline(client).process(text, now=datetime.now())
    return items_service.list_active(ItemType.TASK)[-1]


# --- the fixed list of categories -------------------------------------------


def test_the_default_list_holds_until_something_is_stored():
    assert len(taxonomy.categories()) == 10
    assert all(name == name.strip() and name for name in taxonomy.categories())


def test_a_category_resolves_by_slug_and_an_unknown_one_not_at_all():
    first = taxonomy.categories()[0]
    assert taxonomy.resolve_category(first.upper()) == first
    assert taxonomy.resolve_category("Stadtwerke") is None
    assert taxonomy.resolve_category(None) is None
    assert taxonomy.resolve_category("") is None


def test_adding_a_category_keeps_the_defaults_and_never_doubles():
    before = taxonomy.categories()
    assert taxonomy.add_category("  Garten ") == "Garten"
    assert taxonomy.categories() == [*before, "Garten"]
    assert taxonomy.add_category("garten") == "Garten"
    assert taxonomy.categories().count("Garten") == 1
    assert "Garten" in (settings.get("categories") or "")


@pytest.mark.parametrize("bad", ["", "  ", "###", "x" * 201])
def test_an_empty_or_overlong_category_is_refused(bad):
    with pytest.raises(ValueError):
        taxonomy.add_category(bad)


# --- the words themselves -------------------------------------------------


def test_a_tag_is_one_lowercase_word():
    assert taxonomy.slug("  #Stadtwerke  Kickoff ") == "stadtwerke-kickoff"
    assert taxonomy.slug("Promt Template") == "promt-template"


def test_a_category_is_never_empty():
    assert taxonomy.ensure_category("Stadtwerke") == "Stadtwerke"
    assert taxonomy.ensure_category(None) == taxonomy.default_category()


def test_a_known_category_wins_over_its_own_spelling():
    """Two spellings of one area split a list in two — so the existing one wins."""
    assert taxonomy.ensure_category("stadtwerke", {"Stadtwerke", "Arbeit"}) == "Stadtwerke"


def test_a_missing_category_falls_back_to_the_entry_s_topic():
    assert taxonomy.ensure_category(None, set(), ["stadtwerke"]) == "Stadtwerke"


def test_a_word_that_names_no_topic_is_no_category_either():
    assert taxonomy.ensure_category(None, set(), ["termin"]) == taxonomy.default_category()


def test_tags_are_never_empty():
    assert taxonomy.ensure_tags("Angebot für Stadtwerke kalkulieren") == [
        "angebot",
        "stadtwerke",
        "kalkulieren",
    ]


def test_a_title_of_nothing_but_filler_still_yields_a_tag():
    assert taxonomy.ensure_tags("Termin mit dem Kunden") == ["kunden"]


def test_the_tags_the_model_gave_are_kept_and_tidied():
    tags = taxonomy.ensure_tags("x", ["#Kunde", "kunde", "Angebot "], known={"kunde", "angebot"})

    assert tags == ["kunde", "angebot"]


def test_a_meeting_page_s_topics_come_on_top_of_what_the_model_named():
    page = "## Budget\n40k\n\n## Personal & Rollen\nVertretung"

    tags = taxonomy.ensure_tags("Sitzung", ["projekt"], taxonomy.topics_from_markdown(page))

    assert tags == ["projekt", "budget", "personal-rollen"]


def test_the_topics_of_a_page_are_its_sections():
    page = "# Titel\n\n## Budget\n## Personal\n## Budget\n"

    assert taxonomy.topics_from_markdown(page) == ["budget", "personal"]


def test_a_page_without_sections_has_no_topics():
    assert taxonomy.topics_from_markdown("Nur ein Absatz, keine Zwischenüberschrift.") == []


def test_an_entry_does_not_collect_tags_without_end():
    tags = taxonomy.ensure_tags("x", [f"tag{index}" for index in range(20)])

    assert len(tags) == taxonomy.MAX_TAGS


# --- what the two modes actually write ------------------------------------


def test_a_captured_entry_always_has_a_tag():
    item = _created("Kickoff Stadtwerke am Donnerstag")

    assert item.tags


def test_a_capture_the_model_filed_nowhere_stays_unsorted_but_tagged():
    """No category is made up for it — that is the user's call — but the tags,
    the guarantee a filter relies on, are still filled in."""
    item = _created("Angebot für Stadtwerke kalkulieren")

    assert item.category is None
    assert item.tags


def _drafted(page: str, meta: MeetingMeta | None = None) -> int:
    """A processed meeting capture with its chat message; returns the message id.

    Built the way the worker builds it: the draft first, then `apply_filing`
    while the capture is in hand — that is where the page's topics become tags
    and where the category is settled, so the editor can show both.
    """
    capture = capture_service.enqueue("besprechung", mode=__import__(
        "guppi.db.models", fromlist=["CaptureMode"]).CaptureMode.MEETING)
    summary = {
        "meeting": {
            "title": "Projektupdate Polaris",
            "text": page,
            "category": meta.category if meta else "",
            "tags": list(meta.tags) if meta else [],
        }
    }
    meeting_service.apply_filing(summary, capture)
    with session() as s:
        message = ChatMessage(capture_id=capture.id, summary_json=summary)
        s.add(message)
        s.flush()
        return message.id


def test_an_accepted_meeting_page_carries_its_topics_as_tags():
    message_id = _drafted("## Budget\n40k\n\n## Personal\nVertretung für Larissa")

    item = meeting_service.accept(message_id)

    assert {"budget", "personal"} <= set(item.tags)


def test_an_accepted_meeting_page_keeps_what_the_metadata_call_said():
    message_id = _drafted(
        "## Budget\n40k", MeetingMeta(category="Arbeit", tags=["budget", "einkauf"])
    )

    item = meeting_service.accept(message_id)

    assert item.category == "Arbeit"
    assert {"budget", "einkauf"} <= set(item.tags)


def test_a_page_without_metadata_is_unsorted_but_tagged():
    """The metadata call is a second call that may fail; the filing is not."""
    message_id = _drafted("## Budget\n40k")

    item = meeting_service.accept(message_id)

    assert item.category is None  # "Unsortiert", not a made-up area
    assert "budget" in item.tags


def test_accepting_twice_updates_the_same_entry_with_the_same_filing():
    message_id = _drafted("## Budget\n40k")
    first = meeting_service.accept(message_id)

    second = meeting_service.accept(message_id)

    assert second.id == first.id
    assert second.category == first.category
    assert second.tags == first.tags


def test_the_meeting_pipeline_files_the_page_it_condensed():
    """The draft arrives with its category and tags, not only a title and text."""
    meta = MeetingMeta(category="Polaris", tags=["budget"])
    client = FakeLlmClient(
        {"meeting_notes": ["# Projektupdate\n\n## Budget\n40k"], "meeting_meta": [meta]}
    )

    summary = Pipeline(client).process_meeting("budget bleibt bei 40k")

    assert summary["meeting"]["category"] == "Polaris"
    assert summary["meeting"]["tags"] == ["budget"]


def test_a_failed_metadata_call_does_not_cost_the_page():
    client = FakeLlmClient({"meeting_notes": ["# Projektupdate\n\n## Budget\n40k"]})
    # no "meeting_meta" queued: the fake raises, the pipeline has to survive it

    summary = Pipeline(client).process_meeting("budget bleibt bei 40k")

    assert summary["meeting"]["text"]
    assert summary["meeting"]["category"] == ""  # left to the app to fill in


def test_the_metadata_call_is_shown_the_category_list():
    meta = MeetingMeta(category="Arbeit", tags=["budget"])
    client = FakeLlmClient(
        {"meeting_notes": ["# Projektupdate\n\n## Budget\n40k"], "meeting_meta": [meta]}
    )

    Pipeline(client).process_meeting("budget bleibt bei 40k")

    meta_user = next(user for feature, user in client.calls if feature == "meeting_meta")
    assert all(name in meta_user for name in taxonomy.categories())


def test_the_list_has_an_upper_bound():
    """Every category lengthens the prompt and the grammar of each capture."""
    for index in range(taxonomy.MAX_CATEGORIES - len(taxonomy.categories())):
        taxonomy.add_category(f"Bereich {index}")
    with pytest.raises(ValueError):
        taxonomy.add_category("Einer zu viel")
    assert taxonomy.add_category("Arbeit") == "Arbeit"  # an existing one is still found


def test_the_meeting_schema_restricts_the_category_to_the_list():
    from pydantic import ValidationError
    from guppi.llm import schemas

    schema = schemas.meeting_meta_schema(["Arbeit", "KI"])
    assert schema.model_validate({"category": None, "tags": []})
    with pytest.raises(ValidationError):
        schema.model_validate({"category": "Polaris", "tags": []})


def test_a_salutation_is_no_topic():
    """Lived in (E64): "Abstimmung mit Frau Hofmann" was tagged "frau" — a word
    that would soon stand in the topic map as if it were a subject."""
    assert taxonomy.ensure_tags("Abstimmung mit Frau Hofmann") == ["abstimmung", "hofmann"]
    assert taxonomy.ensure_tags("Herrn Dr. Weber zurückrufen") == ["weber", "zurückrufen"]
