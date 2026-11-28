"""The app's FAQ as help in the Ask mode (E78).

"Wie lege ich eine Serie an?" is a question about GUPPI, not about the user's entries: the answer model gets the FAQ
entries that fit, ranked by shared words in both languages. A question about one's own entries gets none.
"""

from __future__ import annotations

from datetime import datetime

from conftest import FakeLlmClient

from guppi.llm.schemas import AskQuery
from guppi.pipeline import Pipeline
from guppi.services import app_help


def _answer_message(question: str) -> str:
    client = FakeLlmClient({"ask_query": [AskQuery()], "ask_answer": ["Antwort"]})
    Pipeline(client).process_ask(question, datetime(2026, 11, 25, 10, 0))
    return next(user for feature, user in client.calls if feature == "ask_answer")


def test_a_question_about_the_app_finds_its_faq_entry():
    assert app_help.relevant("Wie kann ich etwas diktieren?")[0].key == "start.voice"
    assert app_help.relevant("Where is the save button?")[0].key == "settings.save"


def test_a_question_about_one_s_own_entries_gets_no_faq():
    for question in ("Was steht morgen an?", "Wo ist der Ersatzschlüssel?", "Was wurde im Meeting entschieden?"):
        assert app_help.relevant(question) == []


def test_a_german_question_finds_the_answer_in_an_english_interface(monkeypatch):
    monkeypatch.setattr(app_help, "t", lambda key: f"en:{key}")

    entry = app_help.relevant("Kann ich Jira anbinden?")[0]

    assert (entry.key, entry.question) == ("data.atlassian", "en:faq.data.atlassian.q")


def test_at_most_three_entries_and_none_below_the_threshold():
    assert len(app_help.relevant("Wie funktioniert die Einkaufsliste mit Kategorien und Tags im Chat?")) <= 3
    assert app_help.relevant("Wie kann ich xyzzy?") == []


def test_the_answer_model_reads_the_help_for_a_question_about_the_app():
    message = _answer_message("Wie kann ich ein Meeting aufnehmen?")

    assert "GUPPI help" in message
    assert message.index("GUPPI help") < message.index("Data:")


def test_the_answer_model_reads_no_help_for_a_question_about_entries():
    assert "GUPPI help" not in _answer_message("Was steht morgen an?")


def test_a_question_about_the_app_shows_no_database_request():
    """Seen in the README screenshot (E78): "How do I record a meeting?" showed "where type = APPOINTMENT"."""
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["meeting"])], "ask_answer": ["Antwort"]})

    summary = Pipeline(client).process_ask("How do I record a meeting?", datetime(2026, 11, 25, 10, 0))

    assert "query" not in summary
