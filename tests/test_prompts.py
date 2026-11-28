"""Date support handed to the model must be deterministic (plan §5, lessons #3/#4)."""

from datetime import datetime, timedelta

from guppi.llm import prompts


def test_format_date_carries_the_weekday():
    assert prompts.format_date(datetime(2026, 8, 10)) == "2026-08-10 (Mon)"


def test_upcoming_weekdays_covers_each_weekday_once_and_only_in_the_future():
    now = datetime(2026, 7, 17, 13, 54)  # a Friday
    entries = dict(part.split("=") for part in prompts.upcoming_weekdays(now).split(", "))

    assert len(entries) == 7  # every weekday name exactly once
    for name, iso in entries.items():
        day = datetime.fromisoformat(iso)
        assert day.date() > now.date(), f"{name} must be in the future"
        assert prompts.WEEKDAYS_EN[day.weekday()] == name, f"{name} maps to the wrong date"
        assert day - now < timedelta(days=8)


def test_upcoming_weekdays_resolves_a_weekday_to_its_next_occurrence():
    # Measured failure case: on Fri 2026-07-17 the model answered Wed 07-22 for
    # "Donnerstag"; the table must hand it 07-23 so it never has to compute.
    entries = dict(part.split("=") for part in prompts.upcoming_weekdays(datetime(2026, 7, 17)).split(", "))
    assert entries["Thu"] == "2026-07-23"
    assert entries["Sat"] == "2026-07-18"  # tomorrow
    assert entries["Fri"] == "2026-07-24"  # today's weekday means NEXT week


def test_current_date_line_gives_today_and_the_table():
    line = prompts.current_date_line(datetime(2026, 7, 17, 13, 54))
    assert "Current date: 2026-07-17 (Fri), time 13:54." in line
    assert "Thu=2026-07-23" in line


# --- the extraction prompt, after a big screen reading got cut to a line ----

def test_the_parse_prompt_keeps_material_instead_of_condensing_it():
    """Measured: a 604-character screen reading came back as a 273-character
    note. The rule and its example are what fixed it (546 characters, wording
    and numbers intact) — a 4B model needs to be told and shown."""
    text = prompts.load("parse_items", with_language_rule=False)

    assert "the WHOLE material belongs in notes" in text
    assert "Changing the content is forbidden" in text  # …and what has to survive


def test_a_statement_about_a_product_is_a_note_not_a_purchase():
    """Measured (E45): "Meine Jackengröße bei Vaude ist L" became the shopping
    item "Jacke kaufen". With the rule, 16/16 on a held-out corpus (was 14/16),
    every real purchase still a purchase."""
    text = prompts.load("parse_items", with_language_rule=False)

    assert "A statement of what something IS" in text
    assert "only when the input says it is needed or to be bought" in text


def test_the_parse_prompt_does_not_talk_about_lists_that_are_not_in_the_message():
    """The category and tag bullets once pointed at an "Existing …" list that
    the message no longer carries — a rule about something the model cannot
    see is a rule it cannot follow."""
    text = prompts.load("parse_items", with_language_rule=False)

    assert "Existing categories" not in text
    assert "Existing tags" not in text


def test_the_parse_prompt_asks_for_clean_language_and_forbids_changing_content():
    """Capturing polishes what was dictated; it must not turn a dictation into a
    different statement."""
    text = prompts.load("parse_items", with_language_rule=False)

    assert "Notes are written to be read" in text
    assert "filler words" in text
    assert "Changing the content is forbidden" in text
    assert "Rewriting a" in text  # "…sentence is allowed; losing a clause is not."


# --- one form of address ----------------------------------------------------

from guppi import i18n  # noqa: E402


def test_german_answers_address_the_user_as_du():
    """The app says "du" everywhere; live with qwen3.5:4b the answers switched
    between "Deine Schuhgröße" and "Ihre Kundennummer" from one question to
    the next (E44)."""
    before = i18n.get_language()
    i18n.set_language("de")
    try:
        assert '"du"' in prompts.language_rule()
    finally:
        i18n.set_language(before)


def test_english_has_no_form_of_address_rule():
    before = i18n.get_language()
    i18n.set_language("en")
    try:
        assert '"du"' not in prompts.language_rule()
    finally:
        i18n.set_language(before)
