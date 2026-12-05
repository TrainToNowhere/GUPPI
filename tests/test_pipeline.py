import json
from datetime import datetime, timedelta

import pytest
from conftest import FakeLlmClient
from pydantic import ValidationError

from guppi.db.engine import session
from guppi.db.models import Item, ItemType, Priority
from guppi.i18n import t
from guppi.llm.schemas import (
    AskQuery,
    ParsedCommand,
    ParsedCommands,
    ParsedItem,
    ParsedItems,
    ResearchQuery,
    RouterResult,
    Selection,
)
from guppi.llm import openrouter
from guppi.llm import schemas
from guppi.pipeline import Pipeline
from guppi.services import items as items_service
from guppi.services import research, settings, taxonomy


def route(new_items=False, commands=False, question=False):
    return RouterResult(new_items=new_items, commands=commands, question=question)


def decided(commands=False, question=False, items=()):
    """What the parse call says when there is no router (journal E55)."""
    return ParsedItems(items=list(items), changes_existing=commands, asks_question=question)


def test_capture_creates_items_with_category_and_tags():
    # Must stay in the future: list_active hides appointments 24 h after due_at.
    meeting_at = (datetime.now() + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(type="TASK", title="Jira-Ticket anlegen", tags=["Jira "]),
                        ParsedItem(
                            type="APPOINTMENT",
                            title="Meeting mit Weber",
                            due_date=meeting_at.strftime("%Y-%m-%d"),
                            due_time="14:00",
                        ),
                    ],
                )
            ],
        }
    )
    summary = Pipeline(client).process("Morgen 14:00 Meeting mit Weber", capture_id=None)

    assert [c["title"] for c in summary["created"]] == ["Jira-Ticket anlegen", "Meeting mit Weber"]
    tasks = items_service.list_active(ItemType.TASK)
    assert tasks[0].tags == ["jira"]  # normalized
    appointments = items_service.list_active(ItemType.APPOINTMENT)
    assert appointments[0].due_at == meeting_at


def test_implausible_date_triggers_repair_retry():
    # Must stay in the future: list_active hides appointments 24 h after due_at.
    repaired_at = (datetime.now() + timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    bad = ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="X", due_date="2019-01-01")])
    good = ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="X",
                                         due_date=repaired_at.strftime("%Y-%m-%d"))])
    client = FakeLlmClient(
        {"parse_items": [bad], "parse_items_repair_dates": [good]}
    )
    summary = Pipeline(client).process("Morgen X")
    assert any(feature == "parse_items_repair_dates" for feature, _ in client.calls)
    assert summary["created"][0]["title"] == "X"
    assert items_service.list_active(ItemType.APPOINTMENT)[0].due_at == repaired_at


def test_a_date_the_input_never_mentioned_is_not_stored():
    """Measured: "Wocheneinkauf ..." came back with tomorrow as the due date.

    The current-date line lists every upcoming weekday, and the small model
    treated that list as a default. Without a temporal wording the due date
    must stay empty, whatever the model resolved.
    """
    tomorrow = (datetime.now() + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(
                            type="SHOPPING_ITEM",
                            title="Wocheneinkauf",
                            due_date=tomorrow.strftime("%Y-%m-%d"),
                        ),
                        ParsedItem(
                            type="TASK",
                            title="Wohnung putzen",
                            due_date=tomorrow.strftime("%Y-%m-%d"),
                        ),
                    ]
                )
            ],
        }
    )

    summary = Pipeline(client).process("Wocheneinkauf: Milch, Brot, Käse. Danach die Wohnung putzen.")

    assert summary["created"]
    assert all(items_service.get(entry["id"]).due_at is None for entry in summary["created"])


def test_an_explicit_date_is_still_applied():
    tomorrow = (datetime.now() + timedelta(days=1)).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(
                            type="SHOPPING_ITEM",
                            title="Milch kaufen",
                            due_date=tomorrow.strftime("%Y-%m-%d"),
                        )
                    ]
                )
            ],
        }
    )

    summary = Pipeline(client).process("Milch kaufen morgen")

    assert items_service.get(summary["created"][0]["id"]).due_at == tomorrow


def test_command_unique_hit_applies_without_selection_call():
    target = items_service.create(ItemType.TASK, "Login-Bug fixen")
    items_service.create(ItemType.TASK, "Deployment-Doku lesen")
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="COMPLETE", search_terms=["Login-Bug"], reason="Erledigt.")
                    ]
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")
    assert summary["applied"][0]["item_id"] == target.id
    assert items_service.get(target.id).done is True
    assert not any(feature == "select_target" for feature, _ in client.calls)


def test_ambiguous_command_uses_selection_call():
    first = items_service.create(ItemType.TASK, "Meeting vorbereiten")
    second = items_service.create(ItemType.APPOINTMENT, "Meeting mit Weber")
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(
                            action="SET_DUE",
                            search_terms=["Meeting"],
                            due_date="2026-07-17",
                            due_time="10:00",
                            reason="Verschoben.",
                        )
                    ]
                )
            ],
            "select_target": [Selection(selected_id=second.id)],
        }
    )
    summary = Pipeline(client).process("...", now=datetime(2026, 7, 1))
    assert summary["applied"][0]["item_id"] == second.id
    assert items_service.get(second.id).due_at == datetime(2026, 7, 17, 10, 0)
    assert items_service.get(first.id).due_at is None


def test_command_against_a_nonexistent_entry_is_captured_as_a_new_one():
    """Measured: "termin: heute 14:35, GUPPI testen" comes back from the
    small router model as a SET_DUE against an entry that never existed. The
    capture must not be dropped — the input describes a new appointment."""
    due = (datetime.now() + timedelta(days=1)).replace(hour=14, minute=35, second=0, microsecond=0)
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(
                            action="SET_DUE",
                            search_terms=["GUPPI testen"],
                            due_date=due.strftime("%Y-%m-%d"),
                            due_time="14:35",
                            reason="Termin festgelegt.",
                        )
                    ]
                )
            ],
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(
                            type="APPOINTMENT",
                            title="GUPPI testen",
                            due_date=due.strftime("%Y-%m-%d"),
                            due_time="14:35",
                        )
                    ]
                )
            ],
        }
    )
    summary = Pipeline(client).process("morgen um 14:35 Uhr GUPPI testen")

    assert [c["title"] for c in summary["created"]] == ["GUPPI testen"]
    assert items_service.list_active(ItemType.APPOINTMENT)[0].due_at == due
    assert summary["unresolved"] == []  # the failed command was the misreading


def test_a_delete_that_matches_nothing_never_becomes_a_new_entry():
    """The one guess that is never right: "weg damit" must not create an entry."""
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[ParsedCommand(action="DELETE", search_terms=["Backup"], reason="Weg damit.")]
                )
            ],
            # one "parse_items" queued: a second extraction would fail the test
        }
    )
    summary = Pipeline(client).process("...")

    assert summary["created"] == []
    assert summary["unresolved"] == ["Weg damit."]
    assert items_service.list_active() == []


def test_a_new_entry_misread_as_a_change_is_still_recorded():
    """Review of E55: without a router, the parse call itself can misread
    "termin: heute 14:35, GUPPI testen" as moving an entry that does not exist.
    Asking it again with the same words gets the same answer (the local models
    are deterministic, E50) — so the second ask says that nothing matched."""
    client = FakeLlmClient(
        {
            "parse_items": [
                decided(commands=True),
                ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="GUPPI testen",
                                              due_date=datetime.now().strftime("%Y-%m-%d"), due_time="14:35")]),
            ],
            "parse_commands": [
                ParsedCommands(
                    commands=[ParsedCommand(action="SET_DUE", search_terms=["GUPPI"], due_time="14:35",
                                            reason="Verschoben.")]
                )
            ],
        }
    )

    summary = Pipeline(client).process("termin: heute 14:35, GUPPI testen")

    assert [entry["title"] for entry in summary["created"]] == ["GUPPI testen"]
    assert summary["unresolved"] == []
    second = [user for feature, user in client.calls if feature == "parse_items"][1]
    assert "No existing entry matches" in second


def test_a_repair_round_keeps_what_the_first_call_decided():
    """Review of E55: the repair prompts are about dates and figures; the
    repaired answer must not drop the question the first call saw."""
    bad = ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen", due_date="1999-01-01")], asks_question=True)
    good = ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")])
    client = FakeLlmClient({"parse_items": [bad], "parse_items_repair_dates": [good]})

    parsed = Pipeline(client)._parse_items("Doku lesen, und was habe ich sonst zur Doku?", datetime.now())

    assert parsed.asks_question is True


def test_unmatched_command_reported_not_guessed():
    items_service.create(ItemType.TASK, "A")
    items_service.create(ItemType.TASK, "A B")
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[ParsedCommand(action="DELETE", search_terms=["A"], reason="Weg damit.")]
                )
            ],
            "select_target": [Selection(selected_id=None)],
        }
    )
    summary = Pipeline(client).process("...")
    assert summary["applied"] == []
    assert summary["unresolved"] == ["Weg damit."]
    assert all(item.archived_at is None for item in items_service.list_active())


def test_router_nothing_matched_defaults_to_items():
    client = FakeLlmClient(
        {
            "parse_items": [decided()],
            "parse_items": [ParsedItems(items=[ParsedItem(type="NOTE", title="N")])],
        }
    )
    summary = Pipeline(client).process("...")
    assert summary["created"][0]["title"] == "N"


def test_delete_archives_and_priority_change_keeps_before_value():
    target = items_service.create(ItemType.TASK, "Alte Aufgabe", priority=Priority.LOW)
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(
                            action="SET_PRIORITY",
                            search_terms=["Alte"],
                            priority="HIGH",
                            reason="Hochgestuft.",
                        )
                    ]
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")
    assert summary["applied"][0]["before"] == {"priority": "LOW"}
    assert items_service.get(target.id).priority == Priority.HIGH


def test_question_is_answered_from_fetched_data():
    items_service.create(ItemType.APPOINTMENT, "Review mit Weber", due_at=datetime(2026, 8, 12, 10, 0))
    client = FakeLlmClient(
        {
            "parse_items": [decided(question=True)],
            "ask_query": [AskQuery(period_start="2026-08-01", period_end="2026-08-31")],
            "ask_answer": ["Am 12.08. steht das Review mit Weber an."],
        }
    )
    summary = Pipeline(client).process("Was steht im August an?", now=datetime(2026, 7, 17))

    assert summary["answer"] == "Am 12.08. steht das Review mit Weber an."
    assert summary["created"] == []  # a pure question must not create entries
    # Lesson learned #2: the answer call gets real period data, not a guess.
    answer_user_message = next(user for feature, user in client.calls if feature == "ask_answer")
    assert "Review mit Weber" in answer_user_message
    assert "2026-08-12 (Wed)" in answer_user_message  # weekdays always supplied (#3)


def test_research_answers_from_search_results_and_lists_sources(monkeypatch):
    hits = [
        research.SearchResult("Vue Docs", "https://vuejs.org", "The progressive JavaScript framework."),
        research.SearchResult("Vue GitHub", "https://github.com/vuejs/core", "Source repo."),
    ]
    captured: dict = {}

    def fake_search(query, max_results=6):
        captured["q"] = query
        return hits

    monkeypatch.setattr(research, "search", fake_search)
    client = FakeLlmClient(
        {
            "research_query": [ResearchQuery(query="vue javascript framework")],
            "research": ["Vue is a JavaScript UI framework [1][2]."],
        }
    )
    summary = Pipeline(client).process_research("Was ist Vue?")

    assert captured["q"] == "vue javascript framework"  # model-generated query drives the search
    # Answer synthesized from results, and every source listed for verification.
    assert "Vue is a JavaScript UI framework" in summary["answer"]
    assert "https://vuejs.org" in summary["answer"]
    assert summary["sources"] == [
        {"title": "Vue Docs", "url": "https://vuejs.org"},
        {"title": "Vue GitHub", "url": "https://github.com/vuejs/core"},
    ]
    # The synthesis call must actually receive the fetched snippets (lesson #2).
    answer_user_message = next(user for feature, user in client.calls if feature == "research")
    assert "The progressive JavaScript framework." in answer_user_message


def test_research_can_use_an_explicit_cloud_model(monkeypatch):
    settings.set("research_model", "qwen/qwen3-32b")
    hits = [research.SearchResult("Vue Docs", "https://vuejs.org", "The framework.")]
    monkeypatch.setattr(research, "search", lambda q, max_results=6: hits)
    local = FakeLlmClient({})
    cloud = FakeLlmClient(
        {
            "research_query": [ResearchQuery(query="vue framework")],
            "research": ["Cloud answer [1]."],
        }
    )
    monkeypatch.setattr(openrouter, "client_for_model", lambda model: cloud)

    summary = Pipeline(local).process_research("Was ist Vue?")

    assert "Cloud answer" in summary["answer"]
    assert any(feature == "research" for feature, _ in cloud.calls)
    assert local.calls == []


def test_research_without_results_reports_it_and_skips_the_answer_call(monkeypatch):
    monkeypatch.setattr(research, "search", lambda q, max_results=6: [])
    client = FakeLlmClient({"research_query": [ResearchQuery(query="zzz nonsense")]})

    summary = Pipeline(client).process_research("völliger Unsinn xyz")

    assert summary["sources"] == []
    assert "zzz nonsense" in summary["answer"]
    assert not any(feature == "research" for feature, _ in client.calls)  # no synthesis without data


def test_question_alongside_new_items_does_both():
    client = FakeLlmClient(
        {
            "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")], asks_question=True)],
            "ask_query": [AskQuery(keywords=["Doku"])],
            "ask_answer": ["Sonst nichts zur Doku."],
        }
    )
    summary = Pipeline(client).process("Doku lesen. Was habe ich sonst zur Doku?")
    assert summary["created"][0]["title"] == "Doku lesen"
    assert summary["answer"] == "Sonst nichts zur Doku."


def test_review_reports_over_real_period_data():
    done = items_service.create(ItemType.TASK, "Deployment gefixt")
    items_service.set_done(done.id, True)  # done_at is "now", so the period must be too
    today = datetime.now()
    client = FakeLlmClient(
        {
            "ask_query": [
                AskQuery(
                    period_start=(today - timedelta(days=7)).strftime("%Y-%m-%d"),
                    period_end=today.strftime("%Y-%m-%d"),
                )
            ],
            "review": ["## Erledigt\n- Deployment gefixt"],
        }
    )
    summary = Pipeline(client).process_review("Wochenrückblick", now=today)
    assert summary["answer"].startswith("## Erledigt")
    review_user_message = next(user for feature, user in client.calls if feature == "review")
    assert "Completed in period:" in review_user_message


def test_interactive_answers_do_not_think_but_reviews_do():
    """Thinking costs ~3x wall clock on CPU (see llm/client.py) — only the rare
    quality generations may pay it."""
    client = FakeLlmClient(
        {
            "parse_items": [decided(question=True)],
            "ask_query": [AskQuery(keywords=["x"])],
            "ask_answer": ["Antwort."],
        }
    )
    Pipeline(client).process("Frage?")
    assert client.thinking["ask_answer"] is False

    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["x"])], "review": ["Report"]})
    Pipeline(client).process_review("Rückblick")
    assert client.thinking["review"] is True


def test_series_split_into_occurrences_is_collapsed_to_one_entry():
    """Measured against qwen3:8b: "Jeden zweiten Dienstag Team-Retro 15:30"
    returned two APPOINTMENTs linked to each other (lesson learned #4)."""
    # Must stay in the future: list_active hides appointments 24 h after due_at.
    first = (datetime.now() + timedelta(days=1)).replace(hour=15, minute=30, second=0, microsecond=0)
    second = first + timedelta(days=14)  # the next occurrence of weekly:2
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date=second.strftime("%Y-%m-%d"),
                                   due_time="15:30", recurrence="weekly:2"),
                        ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date=first.strftime("%Y-%m-%d"),
                                   due_time="15:30", recurrence="weekly:2"),
                    ],
                )
            ],
        }
    )
    summary = Pipeline(client).process("Jeden zweiten Dienstag Team-Retro 15:30")

    assert len(summary["created"]) == 1
    appointments = items_service.list_active(ItemType.APPOINTMENT)
    assert len(appointments) == 1
    assert appointments[0].due_at == first  # earliest occurrence kept
    assert appointments[0].recurrence == "weekly:2"


def test_same_title_without_recurrence_is_not_deduped():
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen"),
                                   ParsedItem(type="TASK", title="Doku lesen")])
            ],
        }
    )
    summary = Pipeline(client).process("...")
    assert len(summary["created"]) == 2  # only series entries are collapsed


def test_command_cannot_target_an_entry_created_by_the_same_capture():
    """Measured: a mixed standup input made the model invent a SET_RECURRENCE
    against the note it had just dictated."""
    existing = items_service.create(ItemType.TASK, "Standup-Notizen vom Montag")
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(items=[ParsedItem(type="NOTE", title="Standup-Notizen")], changes_existing=True)
            ],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="SET_RECURRENCE", search_terms=["Standup-Notizen"],
                                      recurrence="weekly:5", reason="Erfundener Befehl.")
                    ]
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")

    new_note = next(i for i in items_service.list_active(ItemType.NOTE) if i.title == "Standup-Notizen")
    assert new_note.recurrence is None  # the fresh entry must not be touched
    # It resolved to the pre-existing entry instead of the new one.
    assert summary["applied"][0]["item_id"] == existing.id


def test_without_attached_entries_no_router_is_asked():
    """The parse call decides (journal E55): one call for a new entry, not two."""
    client = FakeLlmClient({"parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="Paket abholen")])]})

    Pipeline(client).process("Paket bei der Post abholen")

    assert [feature for feature, _ in client.calls] == ["parse_items"]


def test_router_uses_its_own_model_only_when_configured():
    """The router runs only with attached entries now (journal E55), and may run
    on a small model there; an empty setting must not change behaviour."""
    from guppi.services import settings

    attached = items_service.create(ItemType.TASK, "Angehängt")

    class ModelRecordingClient(FakeLlmClient):
        def __init__(self, responses):
            super().__init__(responses)
            self.models: dict[str, str] = {}

        def structured(self, feature, system, user, schema, model):
            self.models[feature] = model
            return super().structured(feature, system, user, schema, model)

    def run() -> dict[str, str]:
        client = ModelRecordingClient(
            {
                "router": [route(new_items=True)],
                "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="T")])],
            }
        )
        Pipeline(client).process("...", context=[attached])
        return client.models

    settings.set("model_standard", "qwen3:8b")
    assert run() == {"router": "qwen3:8b", "parse_items": "qwen3:8b"}  # default: one model

    settings.set("model_router", "qwen3:4b")
    models = run()
    assert models["router"] == "qwen3:4b"
    assert models["parse_items"] == "qwen3:8b"  # extraction stays on the standard model


def test_set_due_without_a_date_is_reported_not_a_silent_clear():
    """Small models drop the date on SET_DUE (BENCHMARK-quick.md); that must not
    wipe an existing due date."""
    target = items_service.create(ItemType.TASK, "Quartalsbericht", due_at=datetime(2026, 8, 1, 9, 0))
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="SET_DUE", search_terms=["Quartalsbericht"],
                                      due_date=None, reason="Verschoben.")
                    ]
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")
    assert summary["applied"] == []
    assert summary["unresolved"] == ["Verschoben."]
    assert items_service.get(target.id).due_at == datetime(2026, 8, 1, 9, 0)  # unchanged


# --- the recurrence the user plainly wrote --------------------------------

MONDAY_AFTERNOON = datetime(2026, 11, 2, 13, 0)  # a Monday, after 06:00


def test_a_missed_weekly_appointment_is_repaired_from_the_words():
    """Measured: a small model returned a one-off TASK for “termin: … jeden
    montag um sechs uhr morgens wiederholen”. The wording is the stronger
    signal; the app makes it the series the user asked for."""
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(
                    items=[ParsedItem(type="TASK", title="Outlook-Termin-Management")]
                )
            ]
        }
    )

    parsed = Pipeline(client)._parse_items(
        "termin: outlook-termin-management (zu/absagen) jeden montag um sechs uhr morgens wiederholen.",
        MONDAY_AFTERNOON,
    )

    item = parsed.items[0]
    assert item.type == "APPOINTMENT"
    assert item.recurrence == "weekly:1"
    assert item.due_date == "2026-11-09"  # next Monday, 06:00 has passed
    assert item.due_time == "06:00"


def test_an_every_second_weekday_keeps_its_step():
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="Retro")])
            ],
            "parse_items_repair_numbers": [
                ParsedItems(
                    items=[ParsedItem(type="APPOINTMENT", title="Retro", due_time="15:30")]
                )
            ],
        }
    )

    parsed = Pipeline(client)._parse_items(
        "jeden zweiten Dienstag um 15:30 Uhr Team-Retro", MONDAY_AFTERNOON
    )

    item = parsed.items[0]
    assert item.recurrence == "weekly:2"
    assert item.due_date == "2026-11-03"
    assert item.due_time == "15:30"


def test_a_daily_series_at_a_bare_hour_starts_at_its_next_occurrence():
    """Measured (E77): "Täglich um 8 Tabletten nehmen" came back as daily:1 without time or date — "um 8" without
    "Uhr" was no time, and a daily series without a date has no first day."""
    plain = ParsedItems(items=[ParsedItem(type="TASK", title="Tabletten nehmen", recurrence="daily:1")])
    client = FakeLlmClient({"parse_items": [plain], "parse_items_repair_numbers": [plain]})

    item = Pipeline(client)._parse_items("Täglich um 8 Tabletten nehmen", MONDAY_AFTERNOON).items[0]

    assert (item.recurrence, item.due_date, item.due_time) == ("daily:1", "2026-11-03", "08:00")


def test_a_daily_series_starts_today_when_its_hour_is_still_ahead():
    plain = ParsedItems(items=[ParsedItem(type="TASK", title="Blumen gießen", recurrence="daily:1")])
    client = FakeLlmClient({"parse_items": [plain], "parse_items_repair_numbers": [plain]})

    item = Pipeline(client)._parse_items("Jeden Tag um 18 Blumen gießen", MONDAY_AFTERNOON).items[0]

    assert (item.due_date, item.due_time) == ("2026-11-02", "18:00")


# --- a date counted from today ----------------------------------------------


@pytest.mark.parametrize("text, due", [
    ("In drei Tagen Bericht fertig machen", "2026-11-05"),
    ("In 3 Tagen Bericht fertig machen", "2026-11-05"),
    ("in einer Woche Zahnreinigung", "2026-11-09"),
    ("In zwei Wochen Zahnreinigung", "2026-11-16"),
    ("in einem Monat Vertrag kündigen", "2026-12-02"),
])
def test_a_date_counted_from_today_is_counted_by_the_app(text, due):
    """Measured (E77): "In drei Tagen …" lost its date — the guard against invented dates knew "in 3 Tagen" but not
    the number as a word, and dropped whatever the model resolved. The app counts it itself."""
    client = FakeLlmClient({"parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="x")])],
                            "parse_items_repair_numbers": [ParsedItems(items=[ParsedItem(type="TASK", title="x")])]})

    item = Pipeline(client)._parse_items(text, MONDAY_AFTERNOON).items[0]

    assert item.due_date == due


def test_a_counted_date_is_left_to_the_model_when_several_entries_share_the_sentence():
    """Which of two entries "in drei Tagen" belongs to is the model's call, not a rule's."""
    both = ParsedItems(items=[ParsedItem(type="TASK", title="Bericht", due_date="2026-11-05"),
                              ParsedItem(type="SHOPPING_ITEM", title="Milch")])
    client = FakeLlmClient({"parse_items": [both]})

    items = Pipeline(client)._parse_items("In drei Tagen Bericht fertig, Milch kaufen", MONDAY_AFTERNOON).items

    assert [item.due_date for item in items] == ["2026-11-05", None]


# --- the fixed category list ------------------------------------------------


def _capture(parsed_item):
    client = FakeLlmClient(
        {
            "parse_items": [ParsedItems(items=[parsed_item])],
        }
    )
    summary = Pipeline(client).process("x", now=datetime(2026, 11, 10, 9, 0))
    return summary, client


def test_a_listed_category_is_kept_in_the_list_s_spelling():
    category = taxonomy.categories()[0]
    summary, _ = _capture(ParsedItem(type="TASK", title="Bericht", category=category.lower(), tags=["bericht"]))
    item = items_service.get(summary["created"][0]["id"])
    assert item.category == category
    assert summary["uncategorised"] == []


@pytest.mark.parametrize("given", [None, "Stadtwerke"])
def test_no_or_an_unlisted_category_lands_unsorted_and_is_reported(given):
    summary, _ = _capture(ParsedItem(type="NOTE", title="Quanten", category=given, tags=["physik"]))
    item = items_service.get(summary["created"][0]["id"])
    assert item.category is None
    assert item.tags == ["physik"]
    assert summary["uncategorised"] == [{"id": item.id, "title": "Quanten"}]




def test_the_model_is_shown_the_category_list():
    _, client = _capture(ParsedItem(type="TASK", title="a", tags=["a"]))
    parse_user = next(user for feature, user in client.calls if feature == "parse_items")
    assert all(name in parse_user for name in taxonomy.categories())


def test_the_schema_restricts_the_category_to_the_list():
    schema = schemas.parsed_items_schema(["Arbeit", "KI"])
    dumped = json.dumps(schema.model_json_schema())
    assert "Arbeit" in dumped and "KI" in dumped
    assert schema.model_validate({"items": [{"type": "TASK", "title": "a", "category": None}]})
    with pytest.raises(ValidationError):
        schema.model_validate({"items": [{"type": "TASK", "title": "a", "category": "Stadtwerke"}]})


def _capture_through_schema(item: dict):
    """The parsed result as the real, restricted schema validates it."""
    parsed = schemas.parsed_items_schema(taxonomy.capture_categories()).model_validate({"items": [item]})
    client = FakeLlmClient({"parse_items": [parsed]})
    return Pipeline(client).process("x", now=datetime(2026, 11, 10, 9, 0))


def test_a_shopping_item_does_not_take_a_general_category_as_its_list():
    """The schema only lets the model pick from the general list — "Haushalt &
    Wohnen" is no shopping list. Without a list named, it goes on the default one."""
    summary = _capture_through_schema(
        {"type": "SHOPPING_ITEM", "title": "Milch", "category": "Haushalt & Wohnen", "tags": ["milch"]}
    )
    item = items_service.get(summary["created"][0]["id"])
    assert item.category == t("shopping.default_list")
    assert summary["uncategorised"] == []


def test_an_appointment_does_not_take_a_general_category():
    summary = _capture_through_schema(
        {"type": "APPOINTMENT", "title": "Zahnarzt", "category": "Gesundheit", "tags": ["zahnarzt"],
         "due_date": "2026-11-12", "due_time": "10:00"}
    )
    item = items_service.get(summary["created"][0]["id"])
    # Not on the appointment list (the user, 2026-12-02): no category rather than a made-up one.
    assert item.category is None


def test_an_appointment_is_filed_under_the_appointment_list():
    summary = _capture_through_schema(
        {"type": "APPOINTMENT", "title": "Urlaub", "category": "Urlaub", "tags": ["urlaub"],
         "due_date": "2026-11-12", "due_time": None}
    )
    assert items_service.get(summary["created"][0]["id"]).category == "Urlaub"


def test_a_task_does_not_take_an_appointment_category():
    summary = _capture_through_schema({"type": "TASK", "title": "Urlaub einreichen", "category": "Urlaub",
                                       "tags": ["urlaub"]})
    assert items_service.get(summary["created"][0]["id"]).category is None


def _set_due_summary(term: str, due: str):
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="SET_DUE", search_terms=[term], due_date=due, reason="Verschoben.")
                    ]
                )
            ],
        }
    )
    return Pipeline(client).process("...")


def test_set_due_keeps_the_planner_rules_of_a_plan_root():
    from guppi.db.models import PlanKind
    from guppi.services import planner

    plan = planner.create_plan("Wochenplanung", PlanKind.WEEK, datetime(2027, 1, 4), datetime(2027, 1, 10, 23, 59))

    summary = _set_due_summary("Wochenplanung", "2027-01-02")

    assert summary["applied"] == []
    assert items_service.get(plan.id).due_at == datetime(2027, 1, 10, 23, 59)


def test_set_due_on_a_step_keeps_its_bar_whole():
    from guppi.db.models import PlanKind
    from guppi.services import planner

    plan = planner.create_plan("Wochenplanung", PlanKind.WEEK, datetime(2027, 1, 4), datetime(2027, 1, 10, 23, 59))
    step = items_service.create(ItemType.TASK, "Schrittchen")
    planner.attach(plan.id, step.id)
    planner.update_item(step.id, start_at=datetime(2027, 1, 6), due_at=datetime(2027, 1, 8))

    _set_due_summary("Schrittchen", "2027-01-05")

    moved = items_service.get(step.id)
    assert moved.start_at <= moved.due_at


def test_deleting_the_last_open_step_completes_the_plan():
    from guppi.db.models import PlanKind
    from guppi.services import planner

    plan = planner.create_plan("Wochenplanung", PlanKind.WEEK, datetime(2027, 1, 4), datetime(2027, 1, 10, 23, 59))
    first = items_service.create(ItemType.TASK, "Erster Schritt")
    second = items_service.create(ItemType.TASK, "Zweiter Schritt")
    planner.attach(plan.id, first.id)
    planner.attach(plan.id, second.id)
    items_service.set_done(first.id, True)
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[ParsedCommand(action="DELETE", search_terms=["Zweiter Schritt"], reason="Weg.")]
                )
            ],
        }
    )

    Pipeline(client).process("...")

    assert items_service.get(plan.id).done is True


# --- found by using the app (2026-11-23): "Verschieb den Zahnarzt auf 10 Uhr" --
# A move to a new time names no day. SET_DUE without a date was dropped as
# invalid, and the chat still read "Zahnarzttermin auf 10:00 verschoben."


def test_a_time_alone_moves_the_entry_on_its_own_day():
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=30, second=0, microsecond=0)
    target = items_service.create(ItemType.APPOINTMENT, "Zahnarzttermin", due_at=tomorrow)
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"], due_time="10:00",
                                      reason="Zahnarzttermin auf 10:00 verschoben.")
                    ]
                )
            ],
        }
    )

    summary = Pipeline(client).process("Verschieb den Zahnarzt auf 10 Uhr")

    assert summary["unresolved"] == []
    assert items_service.get(target.id).due_at == tomorrow.replace(hour=10, minute=0)


def test_a_time_alone_on_an_undated_entry_stays_unresolved():
    items_service.create(ItemType.TASK, "Zahnarzt anrufen")
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"], due_time="10:00", reason="x")
                    ]
                )
            ],
        }
    )

    summary = Pipeline(client).process("Zahnarzt auf 10 Uhr")

    assert summary["unresolved"]


def test_a_time_the_model_dropped_is_read_from_the_sentence():
    """Replayed with qwen3.5:4b: SET_DUE came back with neither date nor time,
    while its own reason said "auf 10:00 verschoben"."""
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=30, second=0, microsecond=0)
    target = items_service.create(ItemType.APPOINTMENT, "Zahnarzttermin", due_at=tomorrow)
    client = FakeLlmClient(
        {
            "parse_items": [decided(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"],
                                      reason="Zahnarzttermin auf 10:00 verschoben.")
                    ]
                )
            ],
        }
    )

    summary = Pipeline(client).process("Verschieb den Zahnarzt auf 10 Uhr")

    assert summary["unresolved"] == []
    assert items_service.get(target.id).due_at == tomorrow.replace(hour=10, minute=0)


# --- review 2026-11-23: the time fallback only when the sentence is unambiguous


def _move(sentence: str, *commands: ParsedCommand) -> dict:
    client = FakeLlmClient({"parse_items": [decided(commands=True)], "parse_commands": [ParsedCommands(commands=list(commands))]})
    return Pipeline(client).process(sentence)


def test_from_one_time_to_another_takes_the_target():
    """Live check after the review: "von 9 Uhr auf 10 Uhr" stayed unresolved,
    while "auf" plainly names where it goes."""
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    target = items_service.create(ItemType.APPOINTMENT, "Zahnarzttermin", due_at=tomorrow)

    summary = _move("Verschieb den Zahnarzt von 9 Uhr auf 10 Uhr",
                    ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"], reason="verschoben"))

    assert summary["applied"] and not summary["unresolved"]
    assert items_service.get(target.id).due_at == tomorrow.replace(hour=10)


def test_two_targets_in_one_sentence_leave_the_move_unresolved():
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    target = items_service.create(ItemType.APPOINTMENT, "Zahnarzttermin", due_at=tomorrow)

    summary = _move("Zahnarzt auf 10 Uhr und Friseur auf 11 Uhr",
                    ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"], reason="verschoben"))

    assert summary["unresolved"] and not summary["applied"]
    assert items_service.get(target.id).due_at == tomorrow


def test_a_move_to_the_time_it_already_has_is_no_move():
    tomorrow = (datetime.now() + timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    items_service.create(ItemType.APPOINTMENT, "Zahnarzttermin", due_at=tomorrow)

    summary = _move("Zahnarzt auf 10 Uhr", ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"], reason="x"))

    assert summary["unresolved"] and not summary["applied"]


# --- E41: the corpus run — the small model names the command, not its content --
# Replayed with qwen3.5:4b on freshly seeded entries: 6 of 12 commands failed,
# four of them with the content in the sentence and missing from the command.


def test_a_priority_dropped_by_the_model_is_read_from_the_sentence():
    target = items_service.create(ItemType.TASK, "Rechnung Müller prüfen")
    summary = _move("Die Rechnung Müller hat hohe Priorität",
                    ParsedCommand(action="SET_PRIORITY", search_terms=["Rechnung", "Müller"], reason="x"))
    assert summary["applied"]
    assert items_service.get(target.id).priority.value == "HIGH"


def test_two_priorities_in_the_sentence_stay_unresolved():
    items_service.create(ItemType.TASK, "Rechnung Müller prüfen")
    summary = _move("Rechnung Müller nicht mehr hoch, eher niedrig",
                    ParsedCommand(action="SET_PRIORITY", search_terms=["Rechnung", "Müller"], reason="x"))
    assert summary["unresolved"] and not summary["applied"]


def test_a_new_title_dropped_by_the_model_is_read_from_the_sentence():
    target = items_service.create(ItemType.TASK, "Präsentation für den Kickoff bauen")
    summary = _move("Benenn die Präsentation um in Kickoff-Folien",
                    ParsedCommand(action="RENAME", search_terms=["Präsentation"], reason="x"))
    assert summary["applied"]
    assert items_service.get(target.id).title == "Kickoff-Folien"


def test_a_weekday_dropped_by_the_model_moves_the_entry_and_keeps_its_time():
    start = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=30, second=0, microsecond=0)
    if start.weekday() == 3:  # already on the Thursday it is moved to: nothing would change (failed on a Wednesday)
        start += timedelta(days=1)
    target = items_service.create(ItemType.APPOINTMENT, "Zahnarzttermin", due_at=start)
    summary = _move("Zahnarzt ist auf Donnerstag verlegt",
                    ParsedCommand(action="SET_DUE", search_terms=["Zahnarzt"], reason="x"))
    moved = items_service.get(target.id).due_at
    assert summary["applied"]
    assert moved.weekday() == 3 and (moved.hour, moved.minute) == (9, 30) and moved > datetime.now()


def test_a_compound_search_term_finds_the_entry_by_its_part():
    target = items_service.create(ItemType.IDEA, "Podcast über lokale KI starten")
    summary = _move("Podcast-Idee kann weg",
                    ParsedCommand(action="DELETE", search_terms=["Podcast-Idee"], reason="x"))
    assert summary["applied"]
    assert items_service.get(target.id).archived_at is not None


def test_a_compound_with_two_real_parts_matching_different_entries_stays_open():
    items_service.create(ItemType.TASK, "Steuer Unterlagen sammeln")
    items_service.create(ItemType.TASK, "Erklärung zum Umzug schreiben")
    summary = _move("Steuer-Erklärung kann weg",
                    ParsedCommand(action="DELETE", search_terms=["Steuer-Erklärung"], reason="x"))
    # Two real parts: which entry is meant is not ours to guess.
    assert summary["unresolved"] and not summary["applied"]


# --- E41: "Druckerpapier hab ich gekauft" — done, not a second item --------


# The day the E41/E48 sentences were written: their model answers name fixed dates around it, and a date more than a
# year before `now` is implausible (E152 — they broke under a clock a year ahead).
ROUTE_NOW = datetime(2026, 11, 23, 12, 0)


def _route_new(sentence: str, *items: ParsedItem) -> dict:
    client = FakeLlmClient({"parse_items": [ParsedItems(items=list(items))]})
    return Pipeline(client).process(sentence, now=ROUTE_NOW)


def test_saying_an_open_item_is_bought_ticks_it_off_instead_of_adding_it():
    paper = items_service.create(ItemType.SHOPPING_ITEM, "Druckerpapier")

    summary = _route_new("Druckerpapier hab ich gekauft", ParsedItem(type="SHOPPING_ITEM", title="Druckerpapier"))

    assert items_service.get(paper.id).done is True
    assert [entry["action"] for entry in summary["applied"]] == ["COMPLETE"]
    assert summary["created"] == []
    # The twin was not kept: one "Druckerpapier" in the whole database.
    assert [item.id for item in items_service.search_filtered("Druckerpapier", "done")] == [paper.id]
    assert items_service.search_filtered("Druckerpapier", "open") == []


def test_without_a_done_word_a_twin_is_still_created():
    items_service.create(ItemType.SHOPPING_ITEM, "Druckerpapier")

    summary = _route_new("Druckerpapier", ParsedItem(type="SHOPPING_ITEM", title="Druckerpapier"))

    assert len(summary["created"]) == 1


def test_a_done_word_without_a_twin_creates_the_entry():
    summary = _route_new("Neue Lampe gekauft", ParsedItem(type="NOTE", title="Neue Lampe gekauft"))

    assert len(summary["created"]) == 1 and not summary["applied"]


# --- E48: "Rechnung Müller erst nächste Woche" — a move, not a second entry --


def test_postponing_an_open_entry_by_its_name_moves_it_instead_of_adding_it():
    bill = items_service.create(ItemType.TASK, "Rechnung Müller", due_at=datetime(2026, 11, 24, 10, 0))

    summary = _route_new("Rechnung Müller erst nächste Woche",
                         ParsedItem(type="TASK", title="Rechnung Müller bezahlen", due_date="2026-11-30"))

    # A new day keeps the entry's time, as a SET_DUE command does.
    assert items_service.get(bill.id).due_at == datetime(2026, 11, 30, 10, 0)
    assert summary["created"] == []
    assert summary["applied"][0]["action"] == "SET_DUE"
    assert summary["applied"][0]["before"] == {"due_at": "2026-11-24T10:00:00"}
    assert [item.id for item in items_service.search_filtered("Rechnung", "all")] == [bill.id]


def test_a_postponement_moves_the_entry_its_words_name_even_when_the_model_changes_the_verb():
    """Lived in (E64): the open entry was "Rechnung Müller schreiben", the model
    made "Rechnung Müller bezahlen" — the old title's words were no longer all in
    the new one, and a twin stood next to the overdue entry. The sentence itself
    names the entry: "Rechnung Müller" is in exactly one open title."""
    bill = items_service.create(ItemType.TASK, "Rechnung Müller schreiben", due_at=datetime(2026, 11, 23, 0, 0))
    items_service.create(ItemType.TASK, "Rechnung Weber prüfen", due_at=datetime(2026, 11, 25, 0, 0))

    summary = _route_new("Rechnung Müller erst nächste Woche Montag",
                         ParsedItem(type="TASK", title="Rechnung Müller bezahlen", due_date="2026-11-30"))

    assert items_service.get(bill.id).due_at == datetime(2026, 11, 30, 0, 0)
    assert summary["created"] == []
    assert summary["applied"][0]["action"] == "SET_DUE"


def test_a_postponement_the_model_wrote_down_as_a_dated_note_still_moves_the_entry():
    """E48 corpus after E55: "Bericht an Jonas kommt erst Donnerstag" came back as
    a NOTE with the new date — still a postponement of the one open entry."""
    report = items_service.create(ItemType.TASK, "Bericht an Jonas", due_at=datetime(2026, 11, 25, 10, 0))

    summary = _route_new("Bericht an Jonas kommt erst Donnerstag",
                         ParsedItem(type="NOTE", title="Bericht an Jonas", due_date="2026-11-26"))

    assert items_service.get(report.id).due_at == datetime(2026, 11, 26, 10, 0)
    assert summary["created"] == []


def test_a_postponement_with_another_verb_moves_the_entry_its_nouns_name():
    """Lived in (E64): "Herrn Weber erst morgen anrufen" — "anrufen" is not in
    "Herrn Weber zurückrufen". In German the nouns and names are capitalised;
    they name the entry, the verb says what to do with it."""
    weber = items_service.create(ItemType.TASK, "Herrn Weber zurückrufen")

    summary = _route_new("Herrn Weber erst morgen anrufen",
                         ParsedItem(type="TASK", title="Herrn Weber anrufen", due_date="2026-11-25"))

    assert items_service.get(weber.id).due_at == datetime(2026, 11, 25, 0, 0)
    assert summary["created"] == []


def test_a_twin_that_is_not_kept_is_not_reported_as_uncategorised():
    """Lived in (E64): the chat said "Für ‚Herrn Weber anrufen‘ passt keine
    Kategorie" about the twin the move had just removed."""
    items_service.create(ItemType.TASK, "Herrn Weber zurückrufen")

    summary = _route_new("Herrn Weber erst morgen anrufen",
                         ParsedItem(type="TASK", title="Herrn Weber anrufen", due_date="2026-11-25"))

    assert summary["created"] == []
    assert summary["uncategorised"] == []


def test_a_ticked_off_purchase_twin_is_not_reported_as_uncategorised():
    items_service.create(ItemType.TASK, "Druckerpapier")

    summary = _route_new("Druckerpapier hab ich gekauft", ParsedItem(type="TASK", title="Druckerpapier"))

    assert summary["created"] == []
    assert summary["uncategorised"] == []


def test_a_postponement_typed_in_lower_case_still_names_its_entry():
    bill = items_service.create(ItemType.TASK, "Rechnung Müller schreiben", due_at=datetime(2026, 11, 23, 0, 0))

    summary = _route_new("rechnung müller erst montag",
                         ParsedItem(type="TASK", title="Rechnung Müller", due_date="2026-11-30"))

    assert items_service.get(bill.id).due_at == datetime(2026, 11, 30, 0, 0)
    assert summary["created"] == []


def test_a_postponement_whose_words_name_two_entries_moves_neither():
    one = items_service.create(ItemType.TASK, "Rechnung Müller schreiben", due_at=datetime(2026, 11, 23, 0, 0))
    two = items_service.create(ItemType.TASK, "Rechnung Müller prüfen", due_at=datetime(2026, 11, 24, 0, 0))

    summary = _route_new("Rechnung Müller erst nächste Woche",
                         ParsedItem(type="TASK", title="Rechnung Müller bezahlen", due_date="2026-11-30"))

    assert len(summary["created"]) == 1
    assert items_service.get(one.id).due_at == datetime(2026, 11, 23, 0, 0)
    assert items_service.get(two.id).due_at == datetime(2026, 11, 24, 0, 0)


def test_a_postponement_with_its_own_time_takes_that_time():
    tyres = items_service.create(ItemType.TASK, "Reifen wechseln", due_at=datetime(2026, 11, 24, 10, 0))

    _route_new("Reifen wechseln lieber am Samstag um 9",
               ParsedItem(type="TASK", title="Reifen wechseln", due_date="2026-11-28", due_time="09:00"))

    assert items_service.get(tyres.id).due_at == datetime(2026, 11, 28, 9, 0)


def test_a_postponement_naming_someone_else_stays_a_new_entry():
    jonas = items_service.create(ItemType.TASK, "Bericht an Jonas", due_at=datetime(2026, 11, 24, 10, 0))

    summary = _route_new("Bericht an Lisa erst Donnerstag",
                         ParsedItem(type="TASK", title="Bericht an Lisa", due_date="2026-11-26"))

    assert len(summary["created"]) == 1 and not summary["applied"]
    assert items_service.get(jonas.id).due_at == datetime(2026, 11, 24, 10, 0)


def test_without_a_postponing_word_a_dated_twin_is_still_created():
    items_service.create(ItemType.TASK, "Präsentation vorbereiten", due_at=datetime(2026, 11, 24, 10, 0))

    summary = _route_new("Präsentation vorbereiten am Mittwoch",
                         ParsedItem(type="TASK", title="Präsentation vorbereiten", due_date="2026-11-25"))

    assert len(summary["created"]) == 1


def test_a_postponement_without_a_new_date_moves_nothing():
    window = items_service.create(ItemType.TASK, "Fenster putzen", due_at=datetime(2026, 11, 24, 10, 0))

    summary = _route_new("Fenster putzen erst irgendwann", ParsedItem(type="TASK", title="Fenster putzen"))

    assert len(summary["created"]) == 1
    assert items_service.get(window.id).due_at == datetime(2026, 11, 24, 10, 0)


def test_a_postponement_matching_two_open_entries_moves_neither():
    first = items_service.create(ItemType.TASK, "Angebot Schulz", due_at=datetime(2026, 11, 24, 10, 0))
    items_service.create(ItemType.TASK, "Angebot Schulz", due_at=datetime(2026, 11, 25, 10, 0))

    summary = _route_new("Angebot Schulz erst Montag",
                         ParsedItem(type="TASK", title="Angebot Schulz", due_date="2026-11-30"))

    assert len(summary["created"]) == 1 and not summary["applied"]
    assert items_service.get(first.id).due_at == datetime(2026, 11, 24, 10, 0)


# --- E85: colibri writes a postponement down as a new appointment -----------


def test_a_postponement_the_model_wrote_down_as_a_dateonly_appointment_moves_the_entry():
    """E83 bench on colibri: "Reifen wechseln lieber am Samstag" came back as an
    APPOINTMENT "Reifen wechseln" on Saturday, next to the open task."""
    tyres = items_service.create(ItemType.TASK, "Reifen wechseln", due_at=datetime(2026, 11, 27, 10, 0))

    summary = _route_new("Reifen wechseln lieber am Samstag",
                         ParsedItem(type="APPOINTMENT", title="Reifen wechseln", due_date="2026-11-28"))

    assert items_service.get(tyres.id).due_at == datetime(2026, 11, 28, 10, 0)
    assert summary["created"] == []


def test_an_appointment_with_a_time_is_a_new_appointment():
    """"Termin beim Steuerberater erst am Freitag um 10" is a meeting with the
    advisor, not the open "Steuerberater anrufen" moved."""
    call = items_service.create(ItemType.TASK, "Steuerberater anrufen", due_at=datetime(2026, 11, 27, 10, 0))

    summary = _route_new("Steuerberater erst am Freitag um 10",
                         ParsedItem(type="APPOINTMENT", title="Steuerberater", due_date="2026-11-28", due_time="10:00"))

    assert items_service.get(call.id).due_at == datetime(2026, 11, 27, 10, 0)
    assert len(summary["created"]) == 1


def test_a_sentence_that_says_termin_keeps_its_appointment():
    call = items_service.create(ItemType.TASK, "Steuerberater anrufen", due_at=datetime(2026, 11, 27, 10, 0))

    summary = _route_new("Termin beim Steuerberater erst am Freitag",
                         ParsedItem(type="APPOINTMENT", title="Termin beim Steuerberater", due_date="2026-11-28"))

    assert items_service.get(call.id).due_at == datetime(2026, 11, 27, 10, 0)
    assert len(summary["created"]) == 1


# --- an empty answer is no answer (2026-11-26, E89) -------------------------


@pytest.mark.parametrize("empty", ["", "   \n"])
def test_an_empty_answer_fails_the_question_instead_of_standing_as_its_answer(empty):
    """Lived in: colibri streamed nothing for 5.6 minutes before it died; the
    question was stored as DONE with a blank bubble and no retry button."""
    from guppi.pipeline import EmptyAnswer

    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Doku"])], "ask_answer": [empty]})
    with pytest.raises(EmptyAnswer):
        Pipeline(client).process_ask("Was habe ich zur Doku?")


def test_an_empty_answer_leaves_the_capture_failed_and_retryable():
    from guppi import worker
    from guppi.db.engine import session
    from guppi.db.models import Capture, CaptureMode, CaptureStatus
    from guppi.services import capture as capture_service

    capture = capture_service.enqueue("Was habe ich zur Doku?", CaptureMode.ASK)
    client = FakeLlmClient({"ask_query": [AskQuery(keywords=["Doku"])], "ask_answer": [""]})
    assert worker.process_one(client) is True
    with session() as s:
        row = s.get(Capture, capture.id)
        assert row.status == CaptureStatus.FAILED
        assert "EmptyAnswer" in row.error_message


def test_an_empty_review_fails_too():
    from guppi.pipeline import EmptyAnswer

    client = FakeLlmClient({"ask_query": [AskQuery()], "review": [""]})
    with pytest.raises(EmptyAnswer):
        Pipeline(client).process_review("Wie war die Woche?")


def test_an_empty_meeting_page_fails_too():
    from guppi.pipeline import EmptyAnswer

    client = FakeLlmClient({"meeting_notes": ["  "]})
    with pytest.raises(EmptyAnswer):
        Pipeline(client).process_meeting("Ich: Hallo. Andere: Hallo zurück.")


# --- a period over notes means when they were written (E90) -----------------


def test_a_period_in_a_question_about_notes_means_when_they_were_added():
    """Real requests (2026-11-26): "type = NOTE and due >= today and due <= today"
    found nothing — 0 of the user's 326 notes have a due date. Asked for notes,
    a period is when they were written."""
    note = items_service.create(ItemType.NOTE, "Gedanken zum Relaunch")
    today = datetime.now().strftime("%Y-%m-%d")
    client = FakeLlmClient({
        "ask_query": [AskQuery(period_start=today, period_end=today, about="due")],
        "ask_answer": ["Eine Notiz."],
    })
    pipeline = Pipeline(client)
    summary = pipeline.process_ask("Welche Notizen habe ich heute geschrieben?")
    data = client.calls[-1][1]
    assert "Gedanken zum Relaunch" in data
    assert "due >=" not in summary.get("query", "")
    assert summary.get("query_count") == 1
    assert note.id


def test_a_period_over_tasks_still_means_their_due_date():
    items_service.create(ItemType.TASK, "Heute angelegt, fällig nächstes Jahr", due_at=datetime(2027, 6, 1, 10, 0))
    today = datetime.now().strftime("%Y-%m-%d")
    client = FakeLlmClient({
        "ask_query": [AskQuery(period_start=today, period_end=today, about="due")],
        "ask_answer": ["Nichts."],
    })
    summary = Pipeline(client).process_ask("Welche Aufgaben sind heute fällig?")
    # (An empty day is also read the other way — the existing fallback; the
    # request itself stays about the due date.)
    assert "due >=" in summary["query"]


# --- whole days and date ranges (the user, 2026-12-02: "termine urlaub; 04. - 08.10.2027, 5 Tage") -------


def _capture_one(item: ParsedItem):
    # The dates must be in the words: a date the user did not say is dropped.
    said = " ".join(datetime.strptime(day, "%Y-%m-%d").strftime("%d.%m.%Y")
                    for day in (item.due_date, item.end_date) if day)
    client = FakeLlmClient({"parse_items": [decided(items=[item])]})
    clock = " - ".join(time for time in (item.due_time, item.end_time) if time)
    summary = Pipeline(client).process(f"termine urlaub; {said} {clock}", capture_id=None)
    return items_service.get(summary["created"][0]["id"])


def _days_ahead(days: int) -> str:
    return (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d")


def test_a_date_range_becomes_one_all_day_appointment_over_every_day():
    # A vacation from the 4th to the 8th was stored as a timed start on the 4th
    # alone — the calendar showed it on one day, at midnight.
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Urlaub", due_date=_days_ahead(10),
                                   end_date=_days_ahead(14)))

    assert item.all_day is True
    assert item.due_at == datetime.strptime(_days_ahead(10), "%Y-%m-%d")
    # The ICS convention (ics_sync._end): the end is exclusive, the day after the last day.
    assert item.end_at == datetime.strptime(_days_ahead(15), "%Y-%m-%d")


def test_a_single_whole_day_is_all_day_until_the_next_morning():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Urlaub", due_date=_days_ahead(10), all_day=True))

    assert item.all_day is True
    assert item.end_at == datetime.strptime(_days_ahead(11), "%Y-%m-%d")


def test_an_appointment_with_a_time_stays_timed():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Zahnarzt", due_date=_days_ahead(10),
                                   due_time="10:00", all_day=True))

    assert item.due_at is not None
    assert item.all_day is False
    assert item.end_at is None


def test_an_end_before_the_start_is_dropped():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Urlaub", due_date=_days_ahead(10),
                                   end_date=_days_ahead(8)))

    assert item.due_at is not None
    assert item.end_at is None
    assert item.all_day is False


def test_a_task_with_a_range_keeps_only_its_due_date():
    # A deadline is a moment; only an appointment covers days.
    item = _capture_one(ParsedItem(type="TASK", title="Bericht", due_date=_days_ahead(10),
                                   end_date=_days_ahead(14)))

    assert item.due_at is not None
    assert item.end_at is None
    assert item.all_day is False


# --- a time span ("15-18 uhr"; the user's captures 46 51 56 67 lost every end) ----


def _at(days: int, clock: str) -> datetime:
    return datetime.strptime(f"{_days_ahead(days)} {clock}", "%Y-%m-%d %H:%M")


def test_a_time_span_keeps_its_end():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Support", due_date=_days_ahead(3),
                                   due_time="15:00", end_time="18:00"))

    assert (item.due_at, item.end_at, item.all_day) == (_at(3, "15:00"), _at(3, "18:00"), False)


def test_a_span_until_midnight_ends_the_next_morning():
    # "von 12-00 uhr party" — 00 is midnight, not noon of the same day.
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Party", due_date=_days_ahead(3),
                                   due_time="12:00", end_time="00:00"))

    assert item.end_at == _at(4, "00:00")


def test_a_night_shift_ends_the_next_day():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Nachtschicht", due_date=_days_ahead(3),
                                   due_time="22:00", end_time="06:00"))

    assert item.end_at == _at(4, "06:00")


def test_a_span_over_days_with_times_is_not_all_day():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Messe", due_date=_days_ahead(3), due_time="15:00",
                                   end_date=_days_ahead(5), end_time="12:00"))

    assert (item.end_at, item.all_day) == (_at(5, "12:00"), False)


def test_an_end_time_without_a_start_time_is_dropped():
    item = _capture_one(ParsedItem(type="APPOINTMENT", title="Support", due_date=_days_ahead(3), end_time="18:00"))

    assert item.end_at is None


def test_a_task_has_no_end_time():
    item = _capture_one(ParsedItem(type="TASK", title="Bericht", due_date=_days_ahead(3), due_time="15:00",
                                   end_time="18:00"))

    assert item.end_at is None


# --- a span the model left half-read is completed from the words (E142's last miss) ------


def _capture_text(text: str, *items: ParsedItem, repaired: bool = False):
    # `repaired`: a figure of the text stays out of the answer, so the number repair round comes (same answer).
    answers = {"parse_items": [decided(items=list(items))]}
    if repaired:
        answers["parse_items_repair_numbers"] = [decided(items=[item.model_copy() for item in items])]
    client = FakeLlmClient(answers)
    summary = Pipeline(client).process(text, capture_id=None)
    return [items_service.get(created["id"]) for created in summary["created"]]


def _weekday_ahead(days: int) -> tuple[str, str]:
    day = datetime.now() + timedelta(days=days)
    return day.strftime("%Y-%m-%d"), day.strftime("%d.%m.")


def test_a_span_until_midnight_the_model_cut_is_completed():
    # Capture 56: "termin samstag von 12-00 uhr party mit robert" — the model kept 12:00 and dropped the end.
    iso, said = _weekday_ahead(3)
    (item,) = _capture_text(f"termin {said} von 12-00 uhr party",
                            ParsedItem(type="APPOINTMENT", title="Party", due_date=iso, due_time="12:00"))

    assert item.end_at == _at(4, "00:00")


def test_an_end_the_model_took_for_the_start_is_put_right():
    # Capture 67: "diesen freitag 6-16 uhr support" was stored at 16:00.
    iso, said = _weekday_ahead(3)
    (item,) = _capture_text(f"{said} 6-16 uhr support",
                            ParsedItem(type="APPOINTMENT", title="Support", due_date=iso, due_time="16:00"))

    assert (item.due_at, item.end_at) == (_at(3, "06:00"), _at(3, "16:00"))


def test_a_span_with_minutes_and_without_uhr_is_read():
    iso, said = _weekday_ahead(3)
    (item,) = _capture_text(f"{said} 14:00-15:30 Abstimmung",
                            ParsedItem(type="APPOINTMENT", title="Abstimmung", due_date=iso, due_time="14:00"))

    assert item.end_at == _at(3, "15:30")


def test_an_end_the_model_gave_is_kept():
    iso, said = _weekday_ahead(3)
    (item,) = _capture_text(f"{said} 15-18 uhr support",
                            ParsedItem(type="APPOINTMENT", title="Support", due_date=iso, due_time="15:00",
                                       end_time="17:00"), repaired=True)

    assert item.end_at == _at(3, "17:00")


def test_two_spans_go_to_the_appointments_they_start():
    iso, said = _weekday_ahead(3)
    first, second = _capture_text(
        f"{said} 9-10 uhr daily, 14-16 uhr review",
        ParsedItem(type="APPOINTMENT", title="Daily", due_date=iso, due_time="09:00"),
        ParsedItem(type="APPOINTMENT", title="Review", due_date=iso, due_time="14:00"),
    )

    assert (first.end_at, second.end_at) == (_at(3, "10:00"), _at(3, "16:00"))


def test_a_range_of_days_is_no_time_span():
    # "04. - 08.10." has no "uhr": days, not hours.
    iso, said = _weekday_ahead(3)
    (item,) = _capture_text(f"{said} 04. - 08.10. um 10 uhr messe",
                            ParsedItem(type="APPOINTMENT", title="Messe", due_date=iso, due_time="10:00"), repaired=True)

    assert item.end_at is None


def test_a_task_takes_no_span():
    iso, said = _weekday_ahead(3)
    (item,) = _capture_text(f"{said} 15-18 uhr bericht schreiben",
                            ParsedItem(type="TASK", title="Bericht schreiben", due_date=iso, due_time="15:00"), repaired=True)

    assert item.end_at is None


def test_the_chat_learns_the_end_and_whether_it_is_all_day():
    client = FakeLlmClient({"parse_items": [decided(items=[ParsedItem(
        type="APPOINTMENT", title="Urlaub", due_date=_days_ahead(10), end_date=_days_ahead(14))])]})
    said = " - ".join(datetime.strptime(d, "%Y-%m-%d").strftime("%d.%m.%Y") for d in (_days_ahead(10), _days_ahead(14)))

    created = Pipeline(client).process(f"urlaub {said}", capture_id=None)["created"][0]

    assert created["all_day"] is True
    assert created["end_at"] == datetime.strptime(_days_ahead(15), "%Y-%m-%d").isoformat(timespec="minutes")


def test_a_meeting_at_the_end_of_another_span_keeps_its_time():
    # "16 uhr meeting, 6-16 uhr support": the meeting at 16:00 is not the span's end taken for a start.
    iso, said = _weekday_ahead(3)
    meeting, support = _capture_text(
        f"{said} 16 uhr meeting, 6-16 uhr support",
        ParsedItem(type="APPOINTMENT", title="Meeting", due_date=iso, due_time="16:00"),
        ParsedItem(type="APPOINTMENT", title="Support", due_date=iso, due_time="06:00"),
    )

    assert (meeting.due_at, meeting.end_at) == (_at(3, "16:00"), None)
    assert (support.due_at, support.end_at) == (_at(3, "06:00"), _at(3, "16:00"))


# --- "aufgaben X:" with a list is one task per line (task 1638) ---------------------------------------------------

BULLETS = (
    "aufgaben lot:\n"
    "- der chatverlauf wird synchronisiert, aber man kommt nicht auf die einträge.\n"
    "- in der app fehlt ein X button im editor.\n"
    "- der editor in der app hat einen zu breiten rand."
)
SEMICOLONS = (
    "aufgaben lot: der chatverlauf wird synchronisiert, aber man kommt nicht auf die einträge; "
    "in der app fehlt ein X button im editor; der editor in der app hat einen zu breiten rand;"
)


@pytest.mark.parametrize("text", [BULLETS, SEMICOLONS])
def test_a_listed_capture_parts_are_found(text):
    from guppi.pipeline import _listed_parts

    assert len(_listed_parts(text)) == 3


@pytest.mark.parametrize("text", [
    "aufgabe lot: Milch kaufen; Brot",  # one task, a list inside it
    "notiz: a; b; c",
    "aufgaben: nur eine Sache",
    "Zahnarzt morgen; Friseur Freitag",  # no header that names tasks
])
def test_a_capture_without_a_task_list_is_left_alone(text):
    from guppi.pipeline import _listed_parts

    assert _listed_parts(text) == []


def test_a_model_that_merged_the_list_gets_one_round_with_the_parts():
    merged = ParsedItems(items=[ParsedItem(type="TASK", title="Probleme im App-Client", category="Lot")])
    three = ParsedItems(items=[
        ParsedItem(type="TASK", title="Chat verlinkt Einträge", category="Lot"),
        ParsedItem(type="TASK", title="X-Button im Editor", category="Lot"),
        ParsedItem(type="TASK", title="Editor-Rand schmaler", category="Lot"),
    ])
    client = FakeLlmClient({"parse_items": [decided(items=merged.items)], "parse_items_repair_list": [three]})

    summary = Pipeline(client).process(BULLETS, capture_id=None)

    assert [c["title"] for c in summary["created"]] == ["Chat verlinkt Einträge", "X-Button im Editor",
                                                         "Editor-Rand schmaler"]
    repair = next(user for feature, user in client.calls if feature == "parse_items_repair_list")
    assert "3." in repair and "zu breiten rand" in repair


def test_a_model_that_merges_twice_gets_one_task_per_line_in_its_words():
    merged = ParsedItems(items=[ParsedItem(type="TASK", title="Probleme", category="Arbeit")])
    client = FakeLlmClient({"parse_items": [decided(items=merged.items)], "parse_items_repair_list": [merged]})

    summary = Pipeline(client).process(SEMICOLONS, capture_id=None)

    titles = [c["title"] for c in summary["created"]]
    assert len(titles) == 3 and titles[1] == "In der app fehlt ein X button im editor"
    assert {item.category for item in items_service.list_active(ItemType.TASK)} == {"Arbeit"}
