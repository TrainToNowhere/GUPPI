from datetime import datetime, timedelta

from conftest import FakeLlmClient

from mindunload.db.engine import session
from mindunload.db.models import Item, ItemLink, ItemType, Priority
from mindunload.llm.schemas import (
    AskQuery,
    ParsedCommand,
    ParsedCommands,
    ParsedItem,
    ParsedItems,
    ParsedLink,
    ResearchQuery,
    RouterResult,
    Selection,
)
from mindunload.pipeline import Pipeline
from mindunload.services import items as items_service
from mindunload.services import research


def route(new_items=False, commands=False, question=False):
    return RouterResult(new_items=new_items, commands=commands, question=question)


def test_capture_creates_items_and_links():
    # Must stay in the future: list_active hides appointments 24 h after due_at.
    meeting_at = (datetime.now() + timedelta(days=1)).replace(hour=14, minute=0, second=0, microsecond=0)
    client = FakeLlmClient(
        {
            "router": [route(new_items=True)],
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
                    links=[ParsedLink(a_index=0, b_index=1, relation="RELATED")],
                )
            ],
        }
    )
    summary = Pipeline(client).process("...", capture_id=None)

    assert [c["title"] for c in summary["created"]] == ["Jira-Ticket anlegen", "Meeting mit Weber"]
    assert summary["links_created"] == 1
    tasks = items_service.list_active(ItemType.TASK)
    assert tasks[0].tags == ["jira"]  # normalized
    appointments = items_service.list_active(ItemType.APPOINTMENT)
    assert appointments[0].due_at == meeting_at
    with session() as s:
        assert s.query(ItemLink).count() == 1


def test_implausible_date_triggers_repair_retry():
    # Must stay in the future: list_active hides appointments 24 h after due_at.
    repaired_at = (datetime.now() + timedelta(days=3)).replace(hour=0, minute=0, second=0, microsecond=0)
    bad = ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="X", due_date="2019-01-01")])
    good = ParsedItems(items=[ParsedItem(type="APPOINTMENT", title="X",
                                         due_date=repaired_at.strftime("%Y-%m-%d"))])
    client = FakeLlmClient(
        {"router": [route(new_items=True)], "parse_items": [bad], "parse_items_repair": [good]}
    )
    summary = Pipeline(client).process("...")
    assert any(feature == "parse_items_repair" for feature, _ in client.calls)
    assert summary["created"][0]["title"] == "X"
    assert items_service.list_active(ItemType.APPOINTMENT)[0].due_at == repaired_at


def test_command_unique_hit_applies_without_selection_call():
    target = items_service.create(ItemType.TASK, "Login-Bug fixen")
    items_service.create(ItemType.TASK, "Deployment-Doku lesen")
    client = FakeLlmClient(
        {
            "router": [route(commands=True)],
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
            "router": [route(commands=True)],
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
    summary = Pipeline(client).process("...")
    assert summary["applied"][0]["item_id"] == second.id
    assert items_service.get(second.id).due_at == datetime(2026, 7, 17, 10, 0)
    assert items_service.get(first.id).due_at is None


def test_command_against_a_nonexistent_entry_is_captured_as_a_new_one():
    """Measured: "termin: heute 14:35, MindUnloadDesktop testen" comes back from the
    small router model as a SET_DUE against an entry that never existed. The
    capture must not be dropped — the input describes a new appointment."""
    due = (datetime.now() + timedelta(days=1)).replace(hour=14, minute=35, second=0, microsecond=0)
    client = FakeLlmClient(
        {
            "router": [route(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(
                            action="SET_DUE",
                            search_terms=["MindUnloadDesktop testen"],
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
                            title="MindUnloadDesktop testen",
                            due_date=due.strftime("%Y-%m-%d"),
                            due_time="14:35",
                        )
                    ]
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")

    assert [c["title"] for c in summary["created"]] == ["MindUnloadDesktop testen"]
    assert items_service.list_active(ItemType.APPOINTMENT)[0].due_at == due
    assert summary["unresolved"] == []  # the failed command was the misreading


def test_a_delete_that_matches_nothing_never_becomes_a_new_entry():
    """The one guess that is never right: "weg damit" must not create an entry."""
    client = FakeLlmClient(
        {
            "router": [route(commands=True)],
            "parse_commands": [
                ParsedCommands(
                    commands=[ParsedCommand(action="DELETE", search_terms=["Backup"], reason="Weg damit.")]
                )
            ],
            # no "parse_items" queued: reaching extraction would fail the test
        }
    )
    summary = Pipeline(client).process("...")

    assert summary["created"] == []
    assert summary["unresolved"] == ["Weg damit."]
    assert items_service.list_active() == []


def test_unmatched_command_reported_not_guessed():
    items_service.create(ItemType.TASK, "A")
    items_service.create(ItemType.TASK, "A B")
    client = FakeLlmClient(
        {
            "router": [route(commands=True)],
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
            "router": [route()],
            "parse_items": [ParsedItems(items=[ParsedItem(type="NOTE", title="N")])],
        }
    )
    summary = Pipeline(client).process("...")
    assert summary["created"][0]["title"] == "N"


def test_delete_archives_and_priority_change_keeps_before_value():
    target = items_service.create(ItemType.TASK, "Alte Aufgabe", priority=Priority.LOW)
    client = FakeLlmClient(
        {
            "router": [route(commands=True)],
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
            "router": [route(question=True)],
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
        research.SearchResult("Flet Docs", "https://flet.dev", "Build apps in Python."),
        research.SearchResult("Flet GitHub", "https://github.com/flet-dev/flet", "Source repo."),
    ]
    captured: dict = {}

    def fake_search(query, max_results=6):
        captured["q"] = query
        return hits

    monkeypatch.setattr(research, "search", fake_search)
    client = FakeLlmClient(
        {
            "research_query": [ResearchQuery(query="flet python framework")],
            "research": ["Flet is a Python UI framework [1][2]."],
        }
    )
    summary = Pipeline(client).process_research("Was ist Flet?")

    assert captured["q"] == "flet python framework"  # model-generated query drives the search
    # Answer synthesized from results, and every source listed for verification.
    assert "Flet is a Python UI framework" in summary["answer"]
    assert "https://flet.dev" in summary["answer"]
    assert summary["sources"] == [
        {"title": "Flet Docs", "url": "https://flet.dev"},
        {"title": "Flet GitHub", "url": "https://github.com/flet-dev/flet"},
    ]
    # The synthesis call must actually receive the fetched snippets (lesson #2).
    answer_user_message = next(user for feature, user in client.calls if feature == "research")
    assert "Build apps in Python." in answer_user_message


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
            "router": [route(new_items=True, question=True)],
            "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")])],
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
            "router": [route(question=True)],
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
            "router": [route(new_items=True)],
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date=second.strftime("%Y-%m-%d"),
                                   due_time="15:30", recurrence="weekly:2"),
                        ParsedItem(type="APPOINTMENT", title="Team-Retro", due_date=first.strftime("%Y-%m-%d"),
                                   due_time="15:30", recurrence="weekly:2"),
                    ],
                    links=[ParsedLink(a_index=0, b_index=1, relation="RELATED")],
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")

    assert len(summary["created"]) == 1
    appointments = items_service.list_active(ItemType.APPOINTMENT)
    assert len(appointments) == 1
    assert appointments[0].due_at == first  # earliest occurrence kept
    assert appointments[0].recurrence == "weekly:2"
    assert summary["links_created"] == 0  # the link between the two halves is gone with them


def test_dedupe_keeps_distinct_entries_and_remaps_link_indices():
    # Must stay in the future: list_active hides appointments 24 h after due_at.
    first = (datetime.now() + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    second = first + timedelta(days=14)
    client = FakeLlmClient(
        {
            "router": [route(new_items=True)],
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(type="APPOINTMENT", title="Retro", due_date=first.strftime("%Y-%m-%d"),
                                   recurrence="weekly:2"),
                        ParsedItem(type="APPOINTMENT", title="Retro", due_date=second.strftime("%Y-%m-%d"),
                                   recurrence="weekly:2"),  # dropped duplicate at index 1
                        ParsedItem(type="TASK", title="Retro vorbereiten"),
                    ],
                    # index 2 must still mean "Retro vorbereiten" after the drop
                    links=[ParsedLink(a_index=0, b_index=2, relation="RELATED")],
                )
            ],
        }
    )
    summary = Pipeline(client).process("...")

    assert [c["title"] for c in summary["created"]] == ["Retro", "Retro vorbereiten"]
    assert summary["links_created"] == 1
    retro, prep = (items_service.list_active(ItemType.APPOINTMENT)[0],
                   items_service.list_active(ItemType.TASK)[0])
    assert summary["link_keys"] == [[retro.id, prep.id, "RELATED"]]


def test_same_title_without_recurrence_is_not_deduped():
    client = FakeLlmClient(
        {
            "router": [route(new_items=True)],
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
            "router": [route(new_items=True, commands=True)],
            "parse_items": [ParsedItems(items=[ParsedItem(type="NOTE", title="Standup-Notizen")])],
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


def test_router_uses_its_own_model_only_when_configured():
    """Stage 1 may run on a small model; empty setting must not change behaviour."""
    from mindunload.services import settings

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
        Pipeline(client).process("...")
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
            "router": [route(commands=True)],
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
