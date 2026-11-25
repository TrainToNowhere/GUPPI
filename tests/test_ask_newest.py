"""What "Fragen" fetches — and why the newest entries were missing.

A period can mean two things: *when an entry is due* or *when it was added*. The
ask pipeline only ever asked the first question, so "what did I capture today"
came back empty while the entries typed that morning sat in the database — an
entry that was just captured usually has no due date at all, and a filter on
`due_at` cannot see it. Both readings are pinned here.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from conftest import FakeLlmClient

from guppi.db.models import ItemType
from guppi.llm.schemas import AskQuery
from guppi.pipeline import Pipeline
from guppi.services import items as items_service


def _ask(question: str, query: AskQuery, now: datetime) -> str:
    """The Data block the model is given for this question."""
    client = FakeLlmClient({"ask_query": [query], "ask_answer": ["Antwort"]})
    Pipeline(client).process_ask(question, now)
    message = next(user for feature, user in client.calls if feature == "ask_answer")
    return message.split("Data:\n", 1)[1]


def _period_line(question: str, query: AskQuery, now: datetime) -> str:
    """The line above the data that says which period it covers."""
    client = FakeLlmClient({"ask_query": [query], "ask_answer": ["Antwort"]})
    Pipeline(client).process_ask(question, now)
    message = next(user for feature, user in client.calls if feature == "ask_answer")
    return next(line for line in message.splitlines() if line.startswith("Period:"))


def _setup() -> datetime:
    """One entry from earlier that is due next week, then three captured now
    (all without a due date — which is the point)."""
    today = datetime.now()
    items_service.create(
        ItemType.TASK, "Mit Frist in drei Tagen ist nichts", due_at=today + timedelta(days=7)
    )
    items_service.create(ItemType.TASK, "Angebot kalkulieren", notes="Preise prüfen")
    items_service.create(ItemType.NOTE, "Notiz zum Kickoff")
    items_service.create(ItemType.IDEA, "Idee fürs Onboarding")
    return datetime.now()


# --- questions about adding -------------------------------------------------


def test_a_question_about_adding_finds_the_entries_without_a_due_date():
    now = _setup()
    query = AskQuery(
        period_start=now.strftime("%Y-%m-%d"), period_end=now.strftime("%Y-%m-%d"), about="created"
    )

    data = _ask("Was habe ich heute erfasst?", query, now)

    assert "Angebot kalkulieren" in data
    assert "Notiz zum Kickoff" in data
    assert "Idee fürs Onboarding" in data


def test_a_schedule_question_still_filters_by_due_date():
    """The fix must not turn every schedule question into a list of everything."""
    now = _setup()
    query = AskQuery(
        period_start=now.strftime("%Y-%m-%d"),
        period_end=(now + timedelta(days=14)).strftime("%Y-%m-%d"),
    )

    data = _ask("Was steht diese Woche an?", query, now)

    assert "Mit Frist in drei Tagen ist nichts" in data
    assert "Angebot kalkulieren" not in data  # no due date: not on the schedule


def test_a_question_without_a_period_or_a_topic_sees_what_was_just_captured():
    """"What is new?" has neither a period nor a topic — the answer is whatever
    came in, not whatever happened to have a due date."""
    now = _setup()

    data = _ask("Was ist neu?", AskQuery(), now)

    assert "Angebot kalkulieren" in data
    assert "Idee fürs Onboarding" in data


def test_the_data_says_when_an_entry_was_added():
    """A due date says nothing about when something arrived, so a question
    about adding is unanswerable without the creation date."""
    now = _setup()

    data = _ask("Was ist neu?", AskQuery(), now)

    assert "added " in data


def test_a_question_for_a_fact_does_not_carry_the_date_it_was_added():
    """Live with qwen3.5:4b: "Wo ist der Ersatzschlüssel?" was answered right,
    then "Die Notiz wurde am 23.11.2026 hinzugefügt" — 4 of 5 fact answers
    echoed the added date, and asking the prompt not to only halved it. A
    subject question without a period does not ask when; the date stays out."""
    _note("Ersatzschlüssel", "Liegt in der blauen Dose im Flur.")

    data = _ask("Wo ist der Ersatzschlüssel?", AskQuery(keywords=["Ersatzschlüssel"]), datetime.now())

    assert "blauen Dose" in data
    assert "added " not in data


def test_asking_when_something_was_noted_keeps_the_added_date():
    _note("Ersatzschlüssel", "Liegt in der blauen Dose im Flur.")

    data = _ask(
        "Wann habe ich den Ersatzschlüssel notiert?",
        AskQuery(keywords=["Ersatzschlüssel"], about="created"),
        datetime.now(),
    )

    assert "added " in data


def test_newest_first_when_the_question_is_about_adding():
    now = _setup()
    query = AskQuery(
        period_start=(now - timedelta(days=1)).strftime("%Y-%m-%d"),
        period_end=(now + timedelta(days=1)).strftime("%Y-%m-%d"),
        about="created",
    )

    data = _ask("Was habe ich zuletzt erfasst?", query, now)

    lines = [line for line in data.splitlines() if line.startswith("- ")]
    # The idea was captured last of the three, so it leads.
    assert "Idee fürs Onboarding" in lines[0]


def test_the_period_line_says_which_date_it_is_about():
    now = _setup()
    query = AskQuery(period_start=now.strftime("%Y-%m-%d"), about="created")

    line = _period_line("Was habe ich heute erfasst?", query, now)

    assert "the date the entries are added" in line


# --- the safety net ---------------------------------------------------------


def test_a_period_with_nothing_due_falls_back_to_what_was_added():
    """The small router model does not always get `about` right. A period that
    holds nothing, read the other way, beats an answer made of nothing."""
    now = _setup()
    # Tomorrow: today's captures fall inside it, nothing is due in it.
    query = AskQuery(
        period_start=now.strftime("%Y-%m-%d"),
        period_end=(now + timedelta(days=1)).strftime("%Y-%m-%d"),
    )

    data = _ask("Irgendwas mit heute", query, now)

    assert "Angebot kalkulieren" in data


def test_a_long_period_with_nothing_due_stays_empty():
    """An empty schedule is a real answer: "nothing is due in August" must not
    turn into a list of everything that was typed in August."""
    now = _setup()

    data = _ask(
        "Was steht im August an?",
        AskQuery(period_start="2025-08-01", period_end="2025-08-31"),
        now,
    )

    assert data.strip() == "(none)"


def test_a_topic_question_is_unchanged():
    """Keywords search titles, categories, tags and notes — as before."""
    now = _setup()

    data = _ask("Was habe ich zum Kickoff?", AskQuery(keywords=["Kickoff"]), now)

    assert "Notiz zum Kickoff" in data
    assert "Angebot kalkulieren" not in data


# --- the content of an entry, not just its title ---------------------------

from guppi.services import agenda  # noqa: E402
from guppi.services import settings  # noqa: E402


def _note(title: str, notes: str):
    return items_service.create(ItemType.NOTE, title, notes=notes)


def test_the_data_block_carries_the_entry_s_own_text():
    """A question about a budget is answered in the notes, not in the heading."""
    _note("Sprint 42", "Entscheidung: Das Budget bleibt bei 40k.")

    block = agenda.format_items(items_service.list_active(ItemType.NOTE), include_notes=True)

    assert "- [NOTE] Sprint 42" in block
    assert "notes: Entscheidung: Das Budget bleibt bei 40k." in block


def test_the_notes_are_optional():
    """The review keeps the short form, without the notes."""
    _note("Sprint 42", "Das Budget bleibt bei 40k.")

    block = agenda.format_items(items_service.list_active(ItemType.NOTE))

    assert "notes:" not in block


def test_multi_line_notes_become_one_line():
    _note("Protokoll", "Erste Zeile.\n\nZweite Zeile.")

    block = agenda.format_items(items_service.list_active(ItemType.NOTE), include_notes=True)

    assert "notes: Erste Zeile. Zweite Zeile." in block


def test_a_long_note_is_cut_with_a_marker():
    _note("Protokoll", "x" * 5000)

    block = agenda.format_items(items_service.list_active(ItemType.NOTE), include_notes=True)
    excerpt = block.split("notes: ", 1)[1]

    assert excerpt.endswith("…")
    assert len(excerpt) == agenda.NOTES_FEW  # the marker comes out of the room


def test_a_question_that_matched_a_few_entries_may_quote_them():
    """Few entries means there is room: 2000 characters each instead of 400."""
    for index in range(3):
        _note(f"Protokoll {index}", "y" * 1000)

    block = agenda.format_items(items_service.list_active(ItemType.NOTE), include_notes=True)

    assert block.count("y") == 3000  # all three came through whole


def test_a_whole_list_gets_the_gist_of_each_entry():
    for index in range(10):
        _note(f"Protokoll {index}", "z" * 1000)

    block = agenda.format_items(items_service.list_active(ItemType.NOTE), include_notes=True)
    excerpts = [line[len("  notes: ") :] for line in block.splitlines() if line.startswith("  notes: ")]

    assert len(excerpts) == 10
    assert all(len(excerpt) == agenda.NOTES_EACH for excerpt in excerpts)


def test_the_block_stays_inside_what_a_model_can_hold():
    """Ollama drops the overflow silently, so the app has to bound its data."""
    for index in range(40):
        _note(f"Notiz {index}", "Inhalt " * 300)

    block = agenda.format_items(items_service.list_active(ItemType.NOTE), include_notes=True)
    carried = sum(
        len(line[len("  notes: ") :]) for line in block.splitlines() if line.startswith("  notes: ")
    )

    assert carried <= agenda.NOTES_BUDGET
    assert "kept their notes out" in block  # it says so instead of pretending


def test_the_question_pipeline_asks_for_the_notes():
    now = datetime.now()
    _note("Sprint 42", "Das Budget bleibt bei 40k.")

    data = _ask("Was ist mit Sprint 42?", AskQuery(keywords=["Sprint"]), now)

    assert "notes: Das Budget bleibt bei 40k." in data


def test_the_fixed_window_holds_the_largest_data_block_an_answer_gets():
    """Ollama drops what does not fit without a word, so the entries a question
    is answered from must fit: the data block is bounded (agenda.NOTES_BUDGET),
    and the fixed window holds even the largest one."""
    from guppi.llm import client as llm_client
    from guppi.pipeline import ask_num_ctx

    now = datetime.now()
    for index in range(20):
        _note(f"Protokoll {index}", "Sitzung " * 1500)

    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Protokoll"])], "ask_answer": ["Antwort"]})
    Pipeline(client).process_ask("Was steht in den Protokollen?", now)

    assert client.context["ask_answer"] == llm_client.DEFAULT_NUM_CTX
    # and a block that ever outgrew it would get the room it needs
    assert ask_num_ctx("x" * 60_000) > llm_client.DEFAULT_NUM_CTX


def test_the_answer_window_never_shrinks_below_the_fixed_one():
    from guppi.llm import client as llm_client

    now = datetime.now()
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["nichts"])], "ask_answer": ["Antwort"]})

    Pipeline(client).process_ask("Was ist mit nichts?", now)

    assert client.context["ask_answer"] == llm_client.default_num_ctx()


# --- asking by category or tag --------------------------------------------

from guppi.db.models import Priority  # noqa: E402


def _entry(title: str, category: str, tags: list[str], days: int = 2):
    return items_service.create(
        ItemType.TASK,
        title,
        category=category,
        tags=tags,
        due_at=datetime.now() + timedelta(days=days),
    )


def _data(query: AskQuery) -> list[str]:
    return [item.title for item in Pipeline(FakeLlmClient({}))._ask_data(query, None, None, datetime.now())]


def test_a_category_narrows_the_answer_to_that_category():
    _entry("Angebot kalkulieren", "Arbeit", ["kunde"])
    _entry("Steuer machen", "Privat", ["finanzen"])

    assert _data(AskQuery(categories=["Arbeit"])) == ["Angebot kalkulieren"]


def test_a_category_does_not_need_the_period_it_was_asked_with():
    """A category question is about the category, not about the last days."""
    _entry("Fernweh", "Privat", [], days=200)
    _entry("Angebot", "Arbeit", [])

    assert _data(AskQuery(categories=["Privat"])) == ["Fernweh"]


def test_a_period_and_a_category_are_both_honoured():
    _entry("Diese Woche", "Arbeit", [], days=2)
    _entry("Nächsten Monat", "Arbeit", [], days=40)

    now = datetime.now()
    query = AskQuery(
        categories=["Arbeit"],
        period_start=now.strftime("%Y-%m-%d"),
        period_end=(now + timedelta(days=7)).strftime("%Y-%m-%d"),
    )
    data = Pipeline(FakeLlmClient({}))._ask_data(
        query,
        datetime.strptime(query.period_start, "%Y-%m-%d"),
        datetime.strptime(query.period_end, "%Y-%m-%d"),
        now,
    )

    assert [item.title for item in data] == ["Diese Woche"]


def test_a_tag_selects_what_carries_it():
    _entry("Angebot kalkulieren", "Arbeit", ["kunde", "stadtwerke"])
    _entry("Steuer machen", "Privat", ["finanzen"])

    assert _data(AskQuery(tags=["kunde"])) == ["Angebot kalkulieren"]


def test_a_tag_is_asked_for_with_or_without_the_hash():
    _entry("Angebot kalkulieren", "Arbeit", ["kunde"])

    assert _data(AskQuery(tags=["#kunde"])) == ["Angebot kalkulieren"]


def test_two_filters_must_both_hold():
    _entry("Angebot", "Arbeit", ["kunde"])
    _entry("Steuer", "Privat", ["finanzen"])
    _entry("Protokoll", "Arbeit", ["intern"])

    assert _data(AskQuery(categories=["Arbeit"], tags=["kunde"])) == ["Angebot"]


def test_a_tag_nobody_uses_yields_nothing_rather_than_everything():
    _entry("Angebot", "Arbeit", ["kunde"])

    assert _data(AskQuery(tags=["gibtsnicht"])) == []


def test_the_data_block_shows_the_tags():
    """A model can only answer about tags it can see."""
    _entry("Angebot kalkulieren", "Arbeit", ["kunde", "stadtwerke"])

    block = agenda.format_items(items_service.list_active(ItemType.TASK), include_notes=True)

    assert "tags: kunde, stadtwerke" in block


# --- a "#tag" the user typed ----------------------------------------------

from guppi.pipeline import _hashtags  # noqa: E402


def test_a_written_hashtag_is_read_without_a_model():
    assert _hashtags("Was habe ich mit #Meeting?") == ["Meeting"]
    assert _hashtags("Alles mit #kunde und #stadtwerke") == ["kunde", "stadtwerke"]


def test_a_sentence_does_not_contain_tags():
    assert _hashtags("Ich will C# lernen") == []  # the hash follows a word
    assert _hashtags("kein Tag hier") == []


def test_a_full_stop_ends_the_sentence_not_the_tag():
    assert _hashtags("Mail an #support.") == ["support"]


def test_a_typed_hashtag_becomes_a_tag_even_if_the_model_calls_it_a_keyword():
    """The model reads "#kunde" as a keyword about half the time. The hash in
    the question is not a guess, so the app adds it itself."""
    _entry("Angebot", "Arbeit", ["Meeting"])
    _note("Protokoll", "Im Meeting wurde viel besprochen.")  # mentions it, is not tagged
    now = datetime.now()
    client = FakeLlmClient(
        {"ask_query": [AskQuery(keywords=["#Meeting"])], "ask_answer": ["Antwort"]}
    )

    summary = Pipeline(client).process_ask("Was habe ich mit #Meeting?", now)

    data = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Angebot" in data
    assert "Protokoll" not in data
    assert summary["answer"] == "Antwort"


def test_a_hash_keyword_searches_the_tags_not_the_prose():
    _entry("Angebot", "Arbeit", ["kunde"])
    _note("Protokoll", "Das Wort kunde kommt hier vor.")

    assert [item.title for item in agenda.search(["#kunde"])] == ["Angebot"]


def test_a_tag_hit_outranks_a_note_that_merely_mentions_it():
    """The data block spends its note budget in order — so the entry a tag
    question is about has to come first, not the tenth daily that mentions it."""
    tagged = _entry("Protokoll", "Arbeit", ["Meeting"], days=30)
    for index in range(3):
        _note(f"Daily {index}", "Besprechung im Meeting.")

    hits = agenda.search(["Meeting"])

    assert hits[0].id == tagged.id


def test_a_word_the_organizer_uses_as_a_tag_is_asked_as_one():
    """German "Tag" is also "day", so a model reads "Was ist mit dem Tag
    Meeting?" as a schedule question. The data knows better: "Meeting" *is* a
    tag here, so it is used as the filter."""
    _entry("Protokoll", "Arbeit", ["Meeting"], days=30)
    _note("Daily", "Im Meeting wurde viel besprochen.")  # mentions it, no tag
    now = datetime.now()
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Meeting"])], "ask_answer": ["Antwort"]})

    Pipeline(client).process_ask("Was ist mit dem Tag Meeting?", now)

    data = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Protokoll" in data
    assert "Daily" not in data  # the mention alone is not what was asked for


def test_a_keyword_that_is_no_tag_stays_a_search_word():
    _entry("Angebot", "Arbeit", ["kunde"])
    now = datetime.now()
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Angebot"])], "ask_answer": ["Antwort"]})

    Pipeline(client).process_ask("Was ist mit dem Angebot?", now)

    data = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Angebot" in data


def test_the_known_tags_are_the_ones_in_use():
    _entry("Angebot", "Arbeit", ["kunde", "Stadtwerke"])
    _note("Protokoll", "")
    archived = _entry("Alt", "Arbeit", ["weg"])
    items_service.archive(archived.id)

    assert agenda.known_tags() == {"kunde", "stadtwerke"}
