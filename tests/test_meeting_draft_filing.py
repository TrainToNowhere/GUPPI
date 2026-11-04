"""Category and tags are part of the draft, not a decision behind it.

The calendar names the meeting when an appointment covers the recording, the
model reads its topics, and the editor shows both — so the user can correct them
before the page exists. What stands in the editor when the button is pressed is
what the wiki entry gets.
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from mindunload.db.engine import session
from mindunload.db.models import Capture, CaptureMode, ChatMessage, ItemType
from mindunload.services import capture as capture_service
from mindunload.services import items as items_service
from mindunload.services import meeting as meeting_service
from mindunload.services import taxonomy

START = datetime(2026, 11, 3, 9, 0)


def _draft(category: str = "Projekt Polaris", tags: list[str] | None = None) -> int:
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
    message_id = _draft(category="Projekt Polaris")

    assert meeting_service.draft(message_id)["category"] == "Projekt Polaris"


def test_the_draft_carries_tags_to_edit():
    message_id = _draft(tags=["budget", "personal"])

    assert meeting_service.draft(message_id)["tags"] == ["budget", "personal"]


def test_the_topics_of_the_page_are_in_the_draft_s_tags():
    """The editor must not offer fewer tags than the page would get."""
    message_id = _draft(tags=["budget"])

    assert {"budget", "personal"} <= set(meeting_service.draft(message_id)["tags"])


# --- what the user changes sticks ----------------------------------------


def test_a_changed_category_is_what_the_page_gets():
    message_id = _draft(category="Projekt Polaris")

    item = meeting_service.accept(message_id, category="Budgetrunde")

    assert item.category == "Budgetrunde"


def test_a_changed_category_beats_the_calendar():
    """The calendar is a suggestion. After the user has edited the field it is
    the user's word that counts."""
    _appointment("Refinement")
    message_id = _draft()  # apply_filing puts "Refinement" in
    assert meeting_service.draft(message_id)["category"] == "Refinement"

    item = meeting_service.accept(message_id, category="Code-Review")

    assert item.category == "Code-Review"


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


def test_an_emptied_category_field_falls_back_instead_of_storing_nothing():
    message_id = _draft(category="Projekt Polaris")

    item = meeting_service.accept(message_id, category="   ")

    assert item.category  # the page's own topic, never an empty category


def test_saving_a_draft_does_not_accept_it():
    message_id = _draft()

    meeting_service.save_draft(message_id, category="Budgetrunde", tags=["kunde"])

    assert meeting_service.accepted_item(message_id) is None
    assert meeting_service.draft(message_id)["category"] == "Budgetrunde"


def test_the_edited_filing_survives_accepting_twice():
    message_id = _draft()

    first = meeting_service.accept(message_id, category="Budgetrunde", tags=["kunde"])
    second = meeting_service.accept(message_id, category="Budgetrunde", tags=["kunde"])

    assert second.id == first.id
    assert second.category == "Budgetrunde"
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
