"""Category and tags are part of the draft, not a decision behind it.

The model picks a category from the list and reads the topics, the calendar
adds the meeting's name as a tag, and the editor shows both — so the user can correct them
before the page exists. What stands in the editor when the button is pressed is
what the wiki entry gets.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, ChatMessage, ItemType
from guppi.services import capture as capture_service
from guppi.services import items as items_service
from guppi.services import meeting as meeting_service
from guppi.services import taxonomy

START = datetime(2026, 11, 3, 9, 0)


WORK, HEALTH = "Arbeit", "Gesundheit"  # on the default list


def _draft(category: str = WORK, tags: list[str] | None = None) -> int:
    capture = capture_service.start_recording(
        CaptureMode.MEETING, audio_seconds=3600
    )
    with session() as s:
        # The recording ran for an hour and ended when its row was written.
        s.get(Capture, capture.id).created_at = START + timedelta(hours=1)
    summary = {
        "meeting": {
            "title": "Sitzung",
            "text": "## Budget\n40k\n\n## Personal\nVertretung",
            "category": category,
            "tags": tags or ["budget"],
        }
    }
    meeting_service.apply_filing(summary, capture_service.get(capture.id))
    with session() as s:
        message = ChatMessage(capture_id=capture.id, summary_json=summary)
        s.add(message)
        s.flush()
        return message.id


def _appointment(title: str) -> None:
    items_service.create(
        type=ItemType.APPOINTMENT,
        title=title,
        due_at=START,
        end_at=START + timedelta(minutes=60),
    )


# --- what the editor is shown --------------------------------------------


def test_the_draft_carries_a_category_to_edit():
    message_id = _draft(category=WORK)

    assert meeting_service.draft(message_id)["category"] == WORK


def test_the_draft_carries_tags_to_edit():
    message_id = _draft(tags=["budget", "personal"])

    assert meeting_service.draft(message_id)["tags"] == ["budget", "personal"]


def test_the_topics_of_the_page_are_in_the_draft_s_tags():
    """The editor must not offer fewer tags than the page would get."""
    message_id = _draft(tags=["budget"])

    assert {"budget", "personal"} <= set(meeting_service.draft(message_id)["tags"])


# --- what the user changes sticks ----------------------------------------


def test_a_changed_category_is_what_the_page_gets():
    message_id = _draft(category=WORK)

    item = meeting_service.accept(message_id, category=HEALTH)

    assert item.category == HEALTH


def test_the_calendar_tag_is_a_suggestion_the_user_can_take_out():
    """apply_filing puts "refinement" in; after the user has edited the tags it
    is the user's word that counts."""
    _appointment("Refinement")
    message_id = _draft()
    assert "refinement" in meeting_service.draft(message_id)["tags"]

    item = meeting_service.accept(message_id, tags=["budget"])

    assert "refinement" not in item.tags


def test_changed_tags_are_what_the_page_gets():
    message_id = _draft(tags=["budget"])

    item = meeting_service.accept(message_id, tags=["kunde", "angebot"])

    assert set(item.tags) == {"kunde", "angebot"}


def test_an_emptied_tags_field_still_yields_a_tag():
    """A page without a tag cannot be filtered on — the guarantee holds even
    when the field is cleared."""
    message_id = _draft(tags=["budget"])

    item = meeting_service.accept(message_id, tags=[])

    assert item.tags


def test_an_emptied_category_field_is_unsorted():
    message_id = _draft(category=WORK)

    item = meeting_service.accept(message_id, category="   ")

    assert item.category is None  # "Unsortiert" — nothing made up in its place


def test_saving_a_draft_does_not_accept_it():
    message_id = _draft()

    meeting_service.save_draft(message_id, category=HEALTH, tags=["kunde"])

    assert meeting_service.accepted_item(message_id) is None
    assert meeting_service.draft(message_id)["category"] == HEALTH


def test_the_edited_filing_survives_accepting_twice():
    message_id = _draft()

    first = meeting_service.accept(message_id, category=HEALTH, tags=["kunde"])
    second = meeting_service.accept(message_id, category=HEALTH, tags=["kunde"])

    assert second.id == first.id
    assert second.category == HEALTH
    assert second.tags == first.tags


# --- typing tags ----------------------------------------------------------


def test_tags_are_typed_with_commas_and_hashes():
    assert taxonomy.parse_tag_list("kunde, #Budget ; angebot") == ["kunde", "Budget", "angebot"]


def test_the_same_tag_twice_is_one_tag():
    assert taxonomy.parse_tag_list("kunde, Kunde, kunde") == ["kunde"]


def test_an_empty_field_is_no_tag():
    assert taxonomy.parse_tag_list("   ") == []
    assert taxonomy.parse_tag_list(None) == []


def test_a_tag_is_a_label_not_a_sentence():
    long_tag = "ein sehr langer tag der eigentlich kein tag mehr ist sondern ein satz"

    assert len(taxonomy.parse_tag_list(long_tag)[0]) <= taxonomy.MAX_TAG_LENGTH
