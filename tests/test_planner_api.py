"""The planner over HTTP: plans, steps, drafts, suggestions, detaching."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient

from guppi.db.models import PlanKind
from guppi.services import planner, settings
from guppi.web.app import create_app


def _client():
    return TestClient(create_app())


def _plan(client, kind="WEEK"):
    return client.post("/api/plans", json={
        "title": "KW 1", "plan_kind": kind,
        "start_at": "2027-01-04T00:00", "due_at": "2027-01-10T23:59"}).json()


def _step(client, plan, title, parent=None, **patch):
    """A task made through the API and attached to the plan (optionally nested, dated)."""
    item = client.post("/api/items", json={"type": "TASK", "title": title}).json()
    assert client.post(f"/api/plans/{plan['id']}/attach", json={"item_id": item["id"]}).status_code == 200
    if parent is not None:
        patch["parent_id"] = parent["id"]
    if patch:
        response = client.patch(f"/api/items/{item['id']}", json=patch)
        assert response.status_code == 200
        return response.json()
    return item


def test_plan_kind_can_be_changed():
    client = _client()
    plan = _plan(client)
    r = client.patch(f"/api/items/{plan['id']}", json={"plan_kind": "MONTH"})
    assert r.status_code == 200 and r.json()["plan_kind"] == "MONTH"
    assert r.json()["start_at"] == plan["start_at"] and r.json()["due_at"] == plan["due_at"]
    assert client.patch(f"/api/items/{plan['id']}", json={"plan_kind": "QUARTER"}).status_code == 400
    assert client.patch(f"/api/items/{plan['id']}", json={"plan_kind": None}).json()["plan_kind"] == "MONTH"


def test_plan_kind_is_refused_on_plain_entries():
    client = _client()
    task = client.post("/api/items", json={"type": "TASK", "title": "x"}).json()
    assert client.patch(f"/api/items/{task['id']}", json={"plan_kind": "WEEK"}).status_code == 400


def test_planner_round_trip():
    client = _client()
    plan = _plan(client)
    assert plan["plan_kind"] == "WEEK" and plan["type"] == "GOAL"
    assert [p["id"] for p in client.get("/api/plans").json()["plans"]] == [plan["id"]]

    entry = _step(client, plan, "Kartons", start_at="2027-01-05T00:00", due_at="2027-01-06T23:59")
    assert entry["parent_id"] == plan["id"] and entry["start_at"] == "2027-01-05T00:00"
    child = _step(client, plan, "Packband", parent=entry)

    response = client.post(f"/api/plans/{plan['id']}/draft")
    assert response.status_code == 202 and response.json()["status"] == "PENDING"

    body = client.get(f"/api/plans/{plan['id']}").json()
    assert body["plan"]["id"] == plan["id"]
    assert [(e["title"], e["depth"]) for e in body["entries"]] == [("Kartons", 1), ("Packband", 2)]
    assert body["suggestions"] == [] and body["draft"]["status"] == "PENDING"

    detached = client.post(f"/api/items/{entry['id']}/detach").json()
    assert detached["parent_id"] is None
    assert [e["id"] for e in client.get(f"/api/plans/{plan['id']}").json()["entries"]] == [child["id"]]


def test_trees_carries_every_plan_with_its_entries():
    client = _client()
    first = _plan(client)
    second = _plan(client, kind="MONTH")
    _step(client, first, "Kartons")
    _step(client, second, "Angebot")

    trees = client.get("/api/plans/trees").json()["plans"]

    assert [tree["plan"]["id"] for tree in trees] == [first["id"], second["id"]]
    assert [entry["title"] for entry in trees[0]["entries"]] == ["Kartons"]
    assert [entry["title"] for entry in trees[1]["entries"]] == ["Angebot"]


def test_suggestions_accept_and_reject():
    client = _client()
    plan = _plan(client)
    task_a = client.post("/api/items", json={"type": "TASK", "title": "a"}).json()
    task_b = client.post("/api/items", json={"type": "TASK", "title": "b"}).json()
    keep, drop = planner.add_suggestions(plan["id"], [
        {"source_item_id": task_a["id"], "due_at": datetime(2027, 1, 5, 12)},
        {"source_item_id": task_b["id"]},
    ])
    suggestions = client.get(f"/api/plans/{plan['id']}").json()["suggestions"]
    assert [s["title"] for s in suggestions] == ["a", "b"]
    assert [s["source_item_id"] for s in suggestions] == [task_a["id"], task_b["id"]]
    assert suggestions[0]["due_at"] == "2027-01-05T12:00"

    accepted = client.post(f"/api/plan-suggestions/{keep.id}/accept").json()
    assert accepted["id"] == task_a["id"] and accepted["parent_id"] == plan["id"]
    assert client.delete(f"/api/plan-suggestions/{drop.id}").json() == {"ok": True}
    assert client.get(f"/api/plans/{plan['id']}").json()["suggestions"] == []
    assert client.post(f"/api/plan-suggestions/{drop.id}/accept").status_code == 404
    assert client.delete(f"/api/plan-suggestions/{drop.id}").status_code == 404


def test_accepting_a_stale_suggestion_is_a_conflict():
    client = _client()
    plan = _plan(client)
    task = client.post("/api/items", json={"type": "TASK", "title": "a"}).json()
    (suggestion,) = planner.add_suggestions(plan["id"], [{"source_item_id": task["id"]}])
    client.post(f"/api/items/{task['id']}/archive")
    assert client.post(f"/api/plan-suggestions/{suggestion.id}/accept").status_code == 409
    # The stale suggestion was deleted, so a second try is an unknown one.
    assert client.post(f"/api/plan-suggestions/{suggestion.id}/accept").status_code == 404


def test_attach_draft_archive_over_http():
    client = _client()
    plan = _plan(client)
    task = client.post("/api/items", json={"type": "TASK", "title": "Kartons"}).json()
    attached = client.post(f"/api/plans/{plan['id']}/attach", json={"item_id": task["id"]})
    assert attached.status_code == 200 and attached.json()["parent_id"] == plan["id"]
    assert client.post(f"/api/plans/{plan['id']}/attach", json={"item_id": task["id"]}).status_code == 400
    assert client.post(f"/api/plans/{plan['id']}/draft").status_code == 202
    assert client.post(f"/api/plans/{plan['id']}/draft").status_code == 409
    body = client.get(f"/api/plans/{plan['id']}").json()
    assert body["appointments"] == [] and [e["id"] for e in body["entries"]] == [task["id"]]
    assert client.post(f"/api/plans/{plan['id']}/archive").status_code == 200
    assert client.get("/api/plans").json()["plans"] == []
    assert client.get(f"/api/items/{task['id']}").json()["parent_id"] is None
    assert client.post(f"/api/plans/{plan['id']}/entries", json={"title": "x"}).status_code in (404, 405)


def test_attach_a_whole_shopping_list_over_http():
    client = _client()
    plan = _plan(client)

    response = client.post(f"/api/plans/{plan['id']}/attach-list", json={"title": "Baumarkt"})
    assert response.status_code == 200
    step = response.json()
    assert step["title"] == "Baumarkt" and step["parent_id"] == plan["id"]
    assert client.post(f"/api/plans/{plan['id']}/attach-list", json={"title": "  "}).status_code == 400


def test_attach_refusals():
    client = _client()
    plan, other = _plan(client), _plan(client)
    task = client.post("/api/items", json={"type": "TASK", "title": "t"}).json()
    url = f"/api/plans/{plan['id']}/attach"
    assert client.post("/api/plans/9999/attach", json={"item_id": task["id"]}).status_code == 404
    assert client.post(url, json={"item_id": 9999}).status_code == 400
    assert client.post(url, json={"item_id": other["id"]}).status_code == 400       # a plan is no step
    assert client.post(url, json={"item_id": plan["id"]}).status_code == 400
    assert client.post(url, json={}).status_code == 422
    assert client.post(url, json={"item_id": "x"}).status_code == 422
    client.post(f"/api/plans/{plan['id']}/archive")
    assert client.post(url, json={"item_id": task["id"]}).status_code == 400       # archived plan
    assert client.get(f"/api/items/{task['id']}").json()["parent_id"] is None


def test_archive_refusals():
    client = _client()
    task = client.post("/api/items", json={"type": "TASK", "title": "t"}).json()
    assert client.post("/api/plans/9999/archive").status_code == 404
    assert client.post(f"/api/plans/{task['id']}/archive").status_code == 404
    plan = _plan(client)
    assert client.post(f"/api/plans/{plan['id']}/archive").status_code == 200
    assert client.post(f"/api/plans/{plan['id']}/archive").status_code == 404


def test_plan_carries_the_appointments_of_its_period():
    client = _client()
    plan = _plan(client)
    inside = client.post("/api/items", json={
        "type": "APPOINTMENT", "title": "Zahnarzt",
        "due_at": "2027-01-05T10:00", "end_at": "2027-01-05T11:00"}).json()
    client.post("/api/items", json={"type": "APPOINTMENT", "title": "Spaeter", "due_at": "2027-02-05T10:00"})
    appointments = client.get(f"/api/plans/{plan['id']}").json()["appointments"]
    assert appointments == [{"id": inside["id"], "title": "Zahnarzt", "start_at": "2027-01-05T10:00",
                             "end_at": "2027-01-05T11:00", "all_day": False, "category": None}]


def test_patch_moves_span_and_parent_and_rejects_cycle():
    client = _client()
    plan = _plan(client, "PROJECT")
    a = _step(client, plan, "a")
    b = _step(client, plan, "b", parent=a)
    assert client.patch(f"/api/items/{a['id']}", json={"parent_id": b["id"]}).status_code == 400

    moved = client.patch(f"/api/items/{b['id']}", json={
        "start_at": "2027-01-07T00:00", "due_at": "2027-01-06T00:00"}).json()
    assert moved["start_at"] <= moved["due_at"]
    assert client.patch(f"/api/items/{b['id']}", json={"parent_id": plan["id"]}).json()["parent_id"] == plan["id"]
    milestone = client.patch(f"/api/items/{b['id']}", json={"is_milestone": True}).json()
    assert milestone["is_milestone"] is True and milestone["start_at"] is None


def test_errors():
    client = _client()
    assert client.get("/api/plans/9999").status_code == 404
    assert client.post("/api/plans/9999/draft").status_code == 404
    assert client.post("/api/items/9999/detach").status_code == 404
    bad_kind = client.post("/api/plans", json={
        "title": "x", "plan_kind": "DECADE", "start_at": "2027-01-01T00:00", "due_at": "2027-01-02T00:00"})
    assert bad_kind.status_code == 400
    backwards = client.post("/api/plans", json={
        "title": "x", "plan_kind": "DAY", "start_at": "2027-01-02T00:00", "due_at": "2027-01-01T00:00"})
    assert backwards.status_code == 400
    plan = _plan(client)


def test_a_task_is_not_a_plan():
    client = _client()
    task = client.post("/api/items", json={"type": "TASK", "title": "t"}).json()
    assert client.get(f"/api/plans/{task['id']}").status_code == 404


def test_plan_kind_values_match_the_enum():
    client = _client()
    for kind in PlanKind:
        assert _plan(client, kind.value)["plan_kind"] == kind.value



def test_patch_keeps_a_plan_period():
    client = _client()
    plan = _plan(client)
    assert client.patch(f"/api/items/{plan['id']}", json={"start_at": None}).status_code == 400
    assert client.patch(f"/api/items/{plan['id']}", json={"due_at": None}).status_code == 400
    assert client.patch(f"/api/items/{plan['id']}", json={
        "start_at": "2027-01-11T00:00", "due_at": "2027-01-10T00:00"}).status_code == 400
    body = client.get(f"/api/plans/{plan['id']}").json()["plan"]
    assert (body["start_at"], body["due_at"]) == ("2027-01-04T00:00", "2027-01-10T23:59")


def test_patch_null_milestone_is_ignored():
    client = _client()
    plan = _plan(client)
    entry = _step(client, plan, "x")
    response = client.patch(f"/api/items/{entry['id']}", json={"is_milestone": None, "title": "y"})
    assert response.status_code == 200
    assert response.json()["is_milestone"] is False and response.json()["title"] == "y"


def test_patch_parent_rules():
    client = _client()
    plan, other = _plan(client), _plan(client)
    a = _step(client, plan, "a")
    b = _step(client, other, "b")
    loose = client.post("/api/items", json={"type": "TASK", "title": "lose"}).json()
    # A plan root is never nested, and a parent outside every plan is no parent.
    assert client.patch(f"/api/items/{plan['id']}", json={"parent_id": other["id"]}).status_code == 400
    assert client.patch(f"/api/items/{a['id']}", json={"parent_id": loose["id"]}).status_code == 400
    client.post(f"/api/items/{b['id']}/archive")
    assert client.patch(f"/api/items/{a['id']}", json={"parent_id": b["id"]}).status_code == 400
    # Moving a step into another plan is allowed; a loose task can join a plan.
    assert client.patch(f"/api/items/{a['id']}", json={"parent_id": other["id"]}).json()["parent_id"] == other["id"]
    assert client.patch(f"/api/items/{loose['id']}", json={"parent_id": plan["id"]}).json()["parent_id"] == plan["id"]


def test_failed_patch_changes_nothing():
    client = _client()
    plan = _plan(client)
    a = _step(client, plan, "a")
    b = _step(client, plan, "b", parent=a)
    # The cycle is refused — and the title in the same request is not written either.
    assert client.patch(f"/api/items/{a['id']}", json={"parent_id": b["id"], "title": "neu"}).status_code == 400
    assert client.get(f"/api/plans/{plan['id']}").json()["entries"][0]["title"] == "a"


def test_patch_moving_the_end_before_the_start_keeps_the_length():
    client = _client()
    plan = _plan(client)
    entry = _step(client, plan, "x", start_at="2027-01-06T00:00", due_at="2027-01-07T00:00")
    moved = client.patch(f"/api/items/{entry['id']}", json={"due_at": "2027-01-05T00:00"}).json()
    assert (moved["start_at"], moved["due_at"]) == ("2027-01-04T00:00", "2027-01-05T00:00")


def test_inputs_have_a_size_limit():
    client = _client()
    plan = _plan(client)
    assert client.post("/api/plans", json={"title": "x" * 501, "plan_kind": "DAY",
                                           "start_at": "2027-01-01T00:00", "due_at": "2027-01-01T23:59"}).status_code == 422


def test_second_draft_while_one_runs_is_refused():
    client = _client()
    plan = _plan(client)
    assert client.post(f"/api/plans/{plan['id']}/draft").status_code == 202
    assert client.post(f"/api/plans/{plan['id']}/draft").status_code == 409


def test_a_plan_root_keeps_its_type():
    client = _client()
    plan = _plan(client)
    assert client.post(f"/api/items/{plan['id']}/convert").status_code == 400
    assert client.patch(f"/api/items/{plan['id']}", json={"type": "TASK"}).status_code == 400
    assert client.patch(f"/api/items/{plan['id']}", json={"type": "GOAL", "title": "KW 2"}).status_code == 200
    assert client.get(f"/api/plans/{plan['id']}").status_code == 200


def test_convert_still_works_on_plain_entries():
    client = _client()
    idea = client.post("/api/items", json={"type": "IDEA", "title": "x"}).json()
    assert client.post(f"/api/items/{idea['id']}/convert").json()["type"] == "TASK"


def test_archiving_the_last_open_step_completes_the_plan():
    client = _client()
    plan = _plan(client)
    done = _step(client, plan, "a")
    open_step = _step(client, plan, "b")
    client.post(f"/api/items/{done['id']}/done", json={"done": True})
    assert client.get(f"/api/items/{plan['id']}").json()["done"] is False
    client.post(f"/api/items/{open_step['id']}/archive")
    assert client.get(f"/api/items/{plan['id']}").json()["done"] is True
    client.post(f"/api/items/{open_step['id']}/restore")
    assert client.get(f"/api/items/{plan['id']}").json()["done"] is False


def test_a_draft_takes_a_wish_a_revision_and_the_cloud_over_http(monkeypatch):
    """#1639: the wish field, "Nachtrag" and the cloud exception reach the draft; the page learns whether a cloud
    model is set up at all."""
    from guppi.services import plan_draft, settings

    client = _client()
    plan = _plan(client)
    assert client.get(f"/api/plans/{plan['id']}").json()["cloud_available"] is False

    response = client.post(f"/api/plans/{plan['id']}/draft", json={"wish": "ruhige Woche", "cloud": True})
    assert response.status_code == 202
    assert response.json()["wish"] == "ruhige Woche" and response.json()["cloud"] is True

    plan_draft.claim_next()
    plan_draft.process_one(__import__("conftest").FakeLlmClient({}))  # none pending
    from guppi.db.engine import session
    from guppi.db.models import DraftStatus, PlanDraft

    with session() as s:
        for row in s.query(PlanDraft).all():
            row.status = DraftStatus.DONE
    revised = client.post(f"/api/plans/{plan['id']}/draft", json={"revise": "Freitag frei"}).json()
    assert revised["wish"] == "ruhige Woche\nNachtrag: Freitag frei" and revised["cloud"] is False

    settings.set("openrouter_api_key", "test-key")
    settings.set("openrouter_model", "some/model")
    assert client.get(f"/api/plans/{plan['id']}").json()["cloud_available"] is True


def test_accept_all_over_http():
    client = _client()
    plan = _plan(client)
    a = client.post("/api/items", json={"type": "TASK", "title": "A"}).json()
    b = client.post("/api/items", json={"type": "TASK", "title": "B"}).json()
    planner.add_suggestions(plan["id"], [{"source_item_id": a["id"]}, {"source_item_id": b["id"]}])

    response = client.post(f"/api/plans/{plan['id']}/suggestions/accept-all")

    assert response.status_code == 200 and response.json() == {"accepted": 2, "stale": 0}
    body = client.get(f"/api/plans/{plan['id']}").json()
    assert body["suggestions"] == [] and {e["title"] for e in body["entries"]} == {"A", "B"}
    assert client.post("/api/plans/9999/suggestions/accept-all").status_code == 404


def test_a_plan_needs_no_kind_and_the_page_learns_about_the_cloud_without_a_plan():
    """Task 1840: the page sends no kind any more. Task 1841: the draft starts in the new-plan dialog."""
    client = _client()
    assert client.get("/api/plans/trees").json() == {"plans": [], "cloud_available": False}
    plan = client.post("/api/plans", json={
        "title": "Umzug", "start_at": "2027-01-04T00:00", "due_at": "2027-01-21T23:59"}).json()
    assert plan["plan_kind"] == "MONTH"


def test_the_appointments_of_a_plan_name_their_category():
    """Task 1844: the page picks which appointments it draws by their category."""
    client = _client()
    plan = _plan(client)
    client.post("/api/items", json={"type": "APPOINTMENT", "title": "Zahnarzt", "category": "Arzt",
                                    "due_at": "2027-01-05T10:00"})
    (row,) = client.get(f"/api/plans/{plan['id']}").json()["appointments"]
    assert row["category"] == "Arzt"


def test_a_plan_names_the_public_holidays_of_its_period():
    """The user, 2026-12-17: holidays are marked in the planner too. No state chosen: none."""
    client = _client()
    plan = client.post("/api/plans", json={
        "title": "Jahreswechsel", "start_at": "2026-12-24T00:00", "due_at": "2027-01-01T23:59"}).json()
    assert client.get(f"/api/plans/{plan['id']}").json()["holidays"] == []
    settings.set("holiday_state", "DE-BY")
    (tree,) = client.get("/api/plans/trees").json()["plans"]
    assert [(day["start"], day["kind"]) for day in tree["holidays"]] == [
        ("2026-12-25", "public"), ("2026-12-26", "public"), ("2027-01-01", "public")]
