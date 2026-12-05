"""The FastAPI frontend speaks the same services as the desktop UI."""

from __future__ import annotations

from datetime import datetime

from fastapi.testclient import TestClient
import pytest

from guppi import paths
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureMode, CaptureStatus, ChatMessage, ItemType
from guppi.services import capture as capture_service, items as items_service, settings as settings_service, voice
from guppi.llm import colibri
from guppi.web.app import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(colibri, "list_models", lambda: [])  # no server asked from a test
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


def test_the_window_and_bootstrap_are_served(client):
    index = client.get("/")
    assert index.status_code == 200
    assert "GUPPI" in index.text

    boot = client.get("/api/bootstrap").json()
    assert boot["language"] in ("de", "en")
    assert any(item["key"] == "nav.today" for item in boot["nav"])
    assert "nav.faq" not in {item["key"] for item in boot["nav"]}
    assert boot["strings"]["nav.shopping"]


def test_the_window_is_asked_for_again_after_an_update(client):
    # Without it a browser or the phone's WebView may keep an old index.html, which names the old bundle (E169).
    assert client.get("/").headers["cache-control"] == "no-cache"


def test_the_bundle_and_fonts_are_served(client):
    import re

    root = client.get("/").text
    asset = re.search(r'/vue-assets/assets/[^"\']+\.js', root)
    assert asset, root
    assert client.get(asset.group(0)).status_code == 200


def test_geist_font_is_served(client):
    names = [p.name for p in (paths.assets_dir() / "fonts").iterdir()]
    assert any(n.startswith("Geist") for n in names)
    assert not any(n.startswith("Inter") for n in names)
    geist = next(n for n in names if n.startswith("Geist") and not n.endswith(".txt"))
    assert client.get(f"/fonts/{geist}").status_code == 200


def test_the_vue_bundle_is_the_frontend(client):
    root = client.get("/")
    assert root.status_code == 200
    assert "/vue-assets/" in root.text


def test_the_settings_schema_carries_the_web_controls(client):
    data = client.get("/api/settings").json()
    keys = {
        field["key"]
        for group in data["groups"]
        for field in group["fields"]
    }
    assert {"language", "autostart", "colibri_base_url", "openrouter_model", "research_model", "mail_sync_secret"} <= keys
    assert [group["key"] for group in data["groups"]] == ["general", "models", "data", "mail"]
    sections = {
        field["section"]
        for group in data["groups"]
        for field in group["fields"]
        if field.get("section")
    }
    assert {"System & Sprache", "Lokale Modelle (colibri)", "Lokale Sicherung"} <= sections


def test_item_crud_uses_the_normal_service(client):
    created = client.post(
        "/api/items",
        json={"type": "SHOPPING_ITEM", "title": "Milch", "category": "Supermarkt"},
    )
    assert created.status_code == 200
    item = created.json()
    assert item["type"] == "SHOPPING_ITEM"

    listing = client.get("/api/items?type=SHOPPING_ITEM&filter=open").json()
    assert [row["title"] for row in listing["items"]] == ["Milch"]

    done = client.post(f"/api/items/{item['id']}/done", json={"done": True})
    assert done.json()["done"] is True
    listing = client.get("/api/items?type=SHOPPING_ITEM&filter=done").json()
    assert [row["title"] for row in listing["items"]] == ["Milch"]


def test_search_crosses_categories_and_skips_archived_items(client):
    payloads = [
        {"type": "TASK", "title": "Nordlicht Angebot"},
        {"type": "IDEA", "title": "Nordlicht Kampagne", "notes": "später ausarbeiten"},
        {"type": "GOAL", "title": "Nordlicht Kundenstamm"},
        {"type": "NOTE", "title": "Nordlicht Notizen", "notes": "Ansprechpartner und Historie"},
        {"type": "SHOPPING_ITEM", "title": "Nordlicht Kaffee"},
        {
            "type": "APPOINTMENT",
            "title": "Nordlicht Termin",
            "due_at": "2026-11-03T10:00",
            "end_at": "2026-11-03T11:00",
        },
    ]
    created = [client.post("/api/items", json=payload).json() for payload in payloads]
    archived = client.post(
        "/api/items",
        json={"type": "TASK", "title": "Nordlicht Archiv"},
    ).json()
    client.post(f"/api/items/{archived['id']}/archive")

    data = client.get("/api/search?query=nordlicht").json()["items"]
    assert {row["type"] for row in data} == {
        "TASK", "IDEA", "GOAL", "NOTE", "SHOPPING_ITEM", "APPOINTMENT",
    }
    assert {row["id"] for row in data} == {row["id"] for row in created}
    assert client.get("/api/search?query=").json()["items"] == []


def test_today_and_appointments_return_the_dashboard_data(client):
    client.post(
        "/api/items",
        json={
            "type": "APPOINTMENT",
            "title": "Kickoff",
            "due_at": "2026-11-02T09:00",
            "end_at": "2026-11-02T10:00",
        },
    )

    week = client.get(
        "/api/appointments?start=2026-11-02T00:00&end=2026-11-09T00:00"
    ).json()
    assert [item["title"] for item in week["items"]] == ["Kickoff"]

    today = client.get("/api/today").json()
    assert "tasks" in today and "appointments" in today and "created_today" in today


def test_recurring_appointments_are_projected_into_future_weeks(client):
    from datetime import datetime, timedelta

    base = (datetime.now() + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    created = client.post(
        "/api/items",
        json={
            "type": "APPOINTMENT",
            "title": "Wöchentlicher Termin",
            "due_at": base.isoformat(timespec="minutes"),
            "recurrence": "weekly:1",
        },
    ).json()
    start = base + timedelta(days=7)
    end = base + timedelta(days=22)

    data = client.get(
        f"/api/appointments?start={start.isoformat(timespec='minutes')}"
        f"&end={end.isoformat(timespec='minutes')}"
    ).json()

    occurrences = [item for item in data["items"] if item["title"] == "Wöchentlicher Termin"]
    assert len(occurrences) == 3
    assert all(item["id"] == created["id"] for item in occurrences)
    assert all(item["occurrence_id"] for item in occurrences)
    assert len({item["occurrence_id"] for item in occurrences}) == 3


def test_one_occurrence_can_be_detached_without_changing_the_series(client):
    from datetime import datetime, timedelta

    base = (datetime.now() + timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    series = client.post(
        "/api/items",
        json={
            "type": "APPOINTMENT", "title": "Serie", "due_at": base.isoformat(timespec="minutes"),
            "end_at": (base + timedelta(hours=1)).isoformat(timespec="minutes"), "recurrence": "weekly:1",
        },
    ).json()
    target = base + timedelta(days=7)

    detached = client.post(
        f"/api/items/{series['id']}/occurrence",
        json={
            "occurrence_at": target.isoformat(timespec="minutes"),
            "title": "Nur dieses Mal verschoben",
            "due_at": (target + timedelta(hours=2)).isoformat(timespec="minutes"),
            "end_at": (target + timedelta(hours=3)).isoformat(timespec="minutes"),
        },
    )
    assert detached.status_code == 200, detached.text
    moved = detached.json()
    assert moved["id"] != series["id"] and moved["recurrence"] is None

    unchanged = client.get(f"/api/items/{series['id']}").json()
    assert unchanged["title"] == "Serie"
    assert unchanged["due_at"] == base.isoformat(timespec="minutes")
    assert unchanged["recurrence_exceptions"] == [target.isoformat(timespec="minutes")]

    week = client.get(
        f"/api/appointments?start={base.isoformat(timespec='minutes')}"
        f"&end={(base + timedelta(days=22)).isoformat(timespec='minutes')}"
    ).json()["items"]
    assert [row["title"] for row in week] == ["Serie", "Nur dieses Mal verschoben", "Serie", "Serie"]
    assert sum(bool(row.get("occurrence_at")) for row in week) == 3


def test_one_occurrence_can_be_deleted_and_restored(client):
    from datetime import datetime, timedelta

    base = (datetime.now() + timedelta(days=2)).replace(hour=9, minute=0, second=0, microsecond=0)
    series = client.post(
        "/api/items",
        json={"type": "APPOINTMENT", "title": "Serie", "due_at": base.isoformat(timespec="minutes"), "recurrence": "weekly:1"},
    ).json()
    target = base + timedelta(days=7)
    body = {"occurrence_at": target.isoformat(timespec="minutes")}

    assert client.post(f"/api/items/{series['id']}/occurrence/archive", json=body).status_code == 200
    week_url = (
        f"/api/appointments?start={target.isoformat(timespec='minutes')}"
        f"&end={(target + timedelta(hours=1)).isoformat(timespec='minutes')}"
    )
    assert client.get(week_url).json()["items"] == []

    assert client.post(f"/api/items/{series['id']}/occurrence/restore", json=body).status_code == 200
    assert [row["title"] for row in client.get(week_url).json()["items"]] == ["Serie"]


def test_appointment_end_must_follow_its_start(client):
    response = client.post(
        "/api/items",
        json={"type": "APPOINTMENT", "title": "Kaputt", "due_at": "2026-11-02T10:00", "end_at": "2026-11-02T09:00"},
    )
    assert response.status_code == 400


def test_appointment_search_spans_the_whole_calendar(client):
    for due in ("2026-01-05T09:00", "2027-01-05T09:00"):
        client.post(
            "/api/items",
            json={"type": "APPOINTMENT", "title": "Jahresgespräch", "due_at": due},
        )
    client.post("/api/items", json={"type": "TASK", "title": "Jahresgespräch vorbereiten"})

    results = client.get("/api/appointments/search?query=Jahresgespräch").json()["items"]

    assert [item["title"] for item in results] == ["Jahresgespräch", "Jahresgespräch"]
    assert {item["type"] for item in results} == {"APPOINTMENT"}
    assert {item["due_at"][:4] for item in results} == {"2026", "2027"}


def test_chat_enqueue_and_read(client):
    sent = client.post("/api/chat", json={"text": "Angebot kalkulieren", "mode": "CAPTURE"})
    assert sent.status_code == 200
    capture = sent.json()["capture"]
    assert capture["status"] == "PENDING"

    history = client.get("/api/chat?mode=CAPTURE").json()
    assert history["turns"][0]["capture"]["raw_text"] == "Angebot kalkulieren"

    assert client.delete(f"/api/chat/{capture['id']}").status_code == 409  # still queued


def test_remove_one_created_entry_over_http(client):
    item = items_service.create(ItemType.TASK, "Nur diese Aufgabe")
    kept = items_service.create(ItemType.TASK, "Diese bleibt")
    with session() as s:
        capture = Capture(raw_text="x", mode=CaptureMode.CAPTURE, status=CaptureStatus.DONE)
        s.add(capture)
        s.flush()
        message = ChatMessage(
            capture_id=capture.id,
            summary_json={
                "created": [
                    {"id": item.id, "type": "TASK", "title": "Nur diese Aufgabe"},
                    {"id": kept.id, "type": "TASK", "title": "Diese bleibt"},
                ]
            },
        )
        s.add(message)
        s.flush()
        message_id = message.id

    assert client.delete(f"/api/chat/message/{message_id}/entry/{item.id}").status_code == 200
    assert items_service.get(item.id) is None
    assert items_service.get(kept.id) is not None
    with session() as s:
        summary = s.get(ChatMessage, message_id).summary_json
        assert [entry["id"] for entry in summary["created"]] == [kept.id]

    # A second delete of the same entry, or one that never belonged to the
    # message, changes nothing.
    assert client.delete(f"/api/chat/message/{message_id}/entry/{item.id}").status_code == 404
    assert client.delete(f"/api/chat/message/{message_id}/entry/4711").status_code == 404
    assert items_service.get(kept.id) is not None


def test_a_created_entry_bubble_carries_the_name_the_entry_has_now(client):
    renamed = items_service.create(ItemType.NOTE, "Gedanken zum Projektupdate am Montag")
    kept = items_service.create(ItemType.NOTE, "Messeplanung")
    with session() as s:
        capture = Capture(raw_text="x", mode=CaptureMode.CAPTURE, status=CaptureStatus.DONE)
        s.add(capture)
        s.flush()
        message = ChatMessage(
            capture_id=capture.id,
            summary_json={
                "created": [
                    {"id": renamed.id, "type": "NOTE", "title": "Gedanken zum Projektupdate am Montag"},
                    {"id": kept.id, "type": "NOTE", "title": "Messeplanung"},
                ]
            },
        )
        s.add(message)
        s.flush()
        message_id = message.id
    assert client.patch(f"/api/items/{renamed.id}", json={"title": "Projektupdate"}).status_code == 200

    turn = client.get("/api/chat?mode=CAPTURE").json()["turns"][0]
    created = {entry["id"]: entry for entry in turn["message"]["summary"]["created"]}
    assert created[renamed.id]["title_now"] == "Projektupdate"
    assert created[renamed.id]["title"] == "Gedanken zum Projektupdate am Montag"
    assert "title_now" not in created[kept.id]
    # The stored answer keeps what the model said: the user's rename is measured against it.
    with session() as s:
        stored = s.get(ChatMessage, message_id).summary_json["created"]
        assert [entry["title"] for entry in stored] == ["Gedanken zum Projektupdate am Montag", "Messeplanung"]


def test_mail_status_shows_the_last_sync_time(client):
    for key, value in {
        "mail_sync_enabled": "1",
        "mail_sync_address": "user@example.org",
        "mail_sync_password": "secret",
        "mail_sync_smtp_host": "smtp.example.org",
        "mail_sync_imap_host": "imap.example.org",
        "mail_sync_secret": "shared-secret",
        "mail_sync_last_sync": "2026-08-01T12:34:56",
    }.items():
        settings_service.set(key, value)

    status = client.get("/api/settings").json()["status"]["mail"]
    assert status == "Zuletzt: 2026-08-01 12:34"


def test_settings_are_read_and_written_as_one_key(client):
    data = client.get("/api/settings").json()
    assert any(group["key"] == "general" for group in data["groups"])
    assert data["db_path"]

    client.patch("/api/settings", json={"key": "reminder_leads", "value": "10,60"})
    assert settings_service.get("reminder_leads") == "10,60"


def test_json_export_and_import_cross_the_web_boundary(client):
    client.post("/api/items", json={"type": "TASK", "title": "Export mich"})
    exported = client.get("/api/export/json")
    assert exported.status_code == 200
    assert "Export mich" in exported.text

    payload = {"items": [{"type": "SHOPPING_ITEM", "title": "Importiert", "listName": "Baumarkt"}]}
    report = client.post("/api/import", json=payload).json()
    assert report["items"] == 1
    assert report["skipped_existing"] == 0  # the settings toast names all three counts
    items = client.get("/api/items?type=SHOPPING_ITEM&filter=all").json()["items"]
    assert any(item["title"] == "Importiert" for item in items)


def test_chat_saves_an_old_meeting_draft_and_returns_the_editor_target_once(client):
    capture = capture_service.enqueue("Meeting Transkript", CaptureMode.MEETING)
    with session() as s:
        row = s.get(type(capture), capture.id)
        row.status = CaptureStatus.DONE
        row.processed_at = datetime.now()
        message = ChatMessage(
            capture_id=capture.id,
            summary_json={
                "meeting": {
                    "title": "Sprint-Planung Q3",
                    "text": "## Budget\n40k",
                    "category": "Projekt Polaris",
                    "tags": ["budget"],
                }
            },
        )
        s.add(message)
        s.flush()
        message_id = message.id

    first = client.get("/api/chat?mode=MEETING").json()
    summary = next(
        turn["message"]["summary"]
        for turn in first["turns"]
        if turn["message"] and turn["message"]["id"] == message_id
    )
    assert summary["meeting_auto_saved"] is True
    item = items_service.get(summary["meeting_open_item_id"])
    assert item is not None and item.title == "Sprint-Planung Q3"

    second = client.get("/api/chat?mode=MEETING").json()
    again = next(
        turn["message"]["summary"]
        for turn in second["turns"]
        if turn["message"] and turn["message"]["id"] == message_id
    )
    assert "meeting_open_item_id" not in again


def test_an_empty_recording_is_refused(client):
    response = client.post(
        "/api/chat/record?mode=CAPTURE", content=b"", headers={"Content-Type": "audio/webm"}
    )
    assert response.status_code == 400


def test_a_browser_recording_is_visible_while_transcription_runs(client, monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    seen = []

    def inspect_then_transcribe(path):
        with session() as s:
            capture = s.query(Capture).order_by(Capture.id.desc()).first()
            seen.append((capture.status, bool(capture.audio_path)))
        return "Wir haben gesprochen.", 2.5

    monkeypatch.setattr(voice, "transcribe_file", inspect_then_transcribe)

    response = client.post(
        "/api/chat/record?mode=MEETING",
        files={"audio": ("recording.webm", b"fake-audio", "audio/webm")},
    )

    assert response.status_code == 200
    assert seen == [(CaptureStatus.TRANSCRIBING, True)]
    assert response.json()["capture"]["status"] == "PENDING"


def test_a_browser_recording_carries_meeting_screen_text(client, monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "recordings_dir", lambda: tmp_path)
    monkeypatch.setattr(voice, "transcribe_file", lambda path: ("Wir haben gesprochen.", 2.5))

    response = client.post(
        "/api/chat/record?mode=MEETING",
        files={"audio": ("recording.webm", b"fake-audio", "audio/webm")},
        data={"screen_text": "Bildschirm (10:00):\nBudget 40.000"},
    )

    assert response.status_code == 200
    capture = response.json()["capture"]
    assert "Wir haben gesprochen." in capture["raw_text"]
    assert "Budget 40.000" in capture["raw_text"]
    assert capture["audio_path"].endswith(".webm")


def test_a_copied_image_path_is_read_on_the_server(client, monkeypatch, tmp_path):
    image = tmp_path / "shot.png"
    image.write_bytes(b"not really a png, OCR is mocked")
    monkeypatch.setattr(
        "guppi.services.clipboard.image_paths", lambda text: [image]
    )

    response = client.post("/api/chat/image-path", json={"text": str(image)})

    assert response.status_code == 200
    assert "text" in response.json()


def test_faq_and_stats_pages_have_data(client):
    faq = client.get("/api/faq").json()
    assert faq["subtitle"]
    assert faq["groups"]
    for group in faq["groups"]:
        assert set(group) == {"key", "title", "items"}
        assert group["title"] and group["items"]
        for item in group["items"]:
            assert set(item) == {"key", "question", "answer"}
            assert item["question"] and item["answer"]

    stats = client.get("/api/stats").json()
    # One payload for both tabs of the page, plus the balance as a state.
    assert stats["period"] == "30d"
    assert "kpis" in stats["entries"] and "kpis" in stats["ai"]
    assert "credits" in stats


def test_the_legacy_inference_endpoint_still_answers(client):
    """Older builds ask for /api/inference; the alias must not break them."""
    legacy = client.get("/api/inference").json()
    assert "entries" in legacy and "ai" in legacy


def test_openrouter_model_endpoint_keeps_the_current_model(client, monkeypatch):
    settings_service.set("openrouter_model", "custom/model")
    monkeypatch.setattr("guppi.llm.openrouter.newest_models", lambda *a, **k: [])

    data = client.get("/api/openrouter/models").json()

    assert any(option["value"] == "custom/model" for option in data["options"])


def test_the_calendar_has_its_own_nav_entry(client):
    keys = [entry["key"] for entry in client.get("/api/bootstrap").json()["nav"]]

    assert keys.index("nav.calendar") == keys.index("nav.today") + 1


def test_bootstrap_nav_matches_the_rail(client):
    nav = client.get("/api/bootstrap").json()["nav"]
    rail = [entry["key"] for entry in nav if entry["rail"]]

    assert [entry["key"] for entry in nav][:4] == ["nav.today", "nav.calendar", "nav.entries", "nav.planner"]
    assert rail == ["nav.today", "nav.calendar", "nav.entries", "nav.planner", "nav.statistics", "nav.settings"]
    # The five lists stay in the nav for the list switcher, but have no rail button.
    assert {"nav.tasks", "nav.shopping", "nav.ideas", "nav.goals", "nav.wiki"} <= {
        entry["key"] for entry in nav if not entry["rail"]
    }


def test_an_occurrence_edit_refuses_fields_a_single_date_cannot_carry(client):
    series = client.post("/api/items", json={
        "type": "APPOINTMENT", "title": "Wöchentlich", "due_at": "2027-01-04T09:00",
        "end_at": "2027-01-04T10:00", "recurrence": "weekly:1"}).json()
    at = "2027-01-11T09:00"
    for body in ({"start_at": "2027-01-11T08:00"}, {"parent_id": 1}, {"done": True}, {"is_milestone": True}):
        response = client.post(f"/api/items/{series['id']}/occurrence", json={"occurrence_at": at, **body})
        assert response.status_code == 422, body
    ok = client.post(f"/api/items/{series['id']}/occurrence", json={
        "occurrence_at": at, "title": "Nur dieses", "due_at": "2027-01-11T10:00",
        "end_at": "2027-01-11T11:00", "type": "APPOINTMENT", "recurrence": None, "priority": "HIGH"})
    assert ok.status_code == 200
    assert ok.json()["title"] == "Nur dieses"


def test_an_rrule_from_another_agent_is_stored_as_the_app_s_rule(client):
    """E115: the MCP description asked for RRULE; FREQ=WEEKLY was stored raw and never repeated."""
    created = client.post("/api/items", json={"type": "APPOINTMENT", "title": "Jour fixe",
                                              "due_at": "2026-12-01T10:00", "recurrence": "FREQ=WEEKLY"}).json()
    assert created["recurrence"] == "weekly:1"

    patched = client.patch(f"/api/items/{created['id']}", json={"recurrence": "FREQ=MONTHLY;INTERVAL=3"}).json()
    assert patched["recurrence"] == "monthly:3"


def test_a_rule_the_app_cannot_repeat_is_refused_with_its_reason(client):
    response = client.post("/api/items", json={"type": "APPOINTMENT", "title": "Kurs",
                                               "due_at": "2026-12-01T10:00", "recurrence": "FREQ=WEEKLY;BYDAY=MO,WE"})
    assert response.status_code == 422
    assert "BYDAY" in response.json()["detail"]
