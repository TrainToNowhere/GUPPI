"""GET /api/holidays and the setting `holiday_state` (journal E119, GUPPI #1490)."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient

from guppi.llm import colibri
from guppi.services import school_holidays, settings as settings_service, voice
from guppi.web.app import create_app

NOVEMBER = {"start": "2027-11-01T00:00:00", "end": "2027-12-01T00:00:00"}


@pytest.fixture
def calls(monkeypatch, tmp_path):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    made: list[tuple[str, int]] = []

    def fake(state, year):
        made.append((state, year))
        if state == "DE-SN":
            return [(date(2027, 11, 17), date(2027, 11, 17), "Buß- und Bettag"),
                    (date(2027, 10, 11), date(2027, 10, 23), "Herbstferien")]
        return [(date(2027, 11, 17), date(2027, 11, 17), "Buß- und Bettag")]

    monkeypatch.setattr(school_holidays, "fetch_year", fake)
    return made


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(colibri, "list_models", lambda: [])
    monkeypatch.setattr(voice, "list_input_devices", lambda: [])
    with TestClient(create_app()) as test_client:
        yield test_client


def test_no_state_no_layer_no_network(client, calls):
    answer = client.get("/api/holidays", params=NOVEMBER).json()
    assert answer == {"days": [], "school_unavailable": False}
    assert calls == []


def test_same_day_in_both_sources_is_a_public_holiday(client, calls):
    settings_service.set("holiday_state", "DE-SN")
    days = client.get("/api/holidays", params=NOVEMBER).json()["days"]
    penance = [day for day in days if day["name"] == "Buß- und Bettag"]
    assert penance == [{"start": "2027-11-17", "end": "2027-11-17", "name": "Buß- und Bettag", "kind": "public"}]


def test_school_only_day_stays_school(client, calls):
    settings_service.set("holiday_state", "DE-BY")
    days = client.get("/api/holidays", params=NOVEMBER).json()["days"]
    assert {"start": "2027-11-17", "end": "2027-11-17", "name": "Buß- und Bettag", "kind": "school"} in days
    assert {"start": "2027-11-01", "end": "2027-11-01", "name": "Allerheiligen", "kind": "public"} in days
    assert calls == [("DE-BY", 2027)]


def test_sorted_by_start_public_first_on_equal_start(client, monkeypatch, tmp_path):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(school_holidays, "fetch_year",
                        lambda state, year: [(date(2027, 5, 18), date(2027, 5, 28), "Pfingstferien"),
                                             (date(2027, 5, 27), date(2027, 5, 27), "Schulfrei")])
    settings_service.set("holiday_state", "DE-BY")
    days = client.get("/api/holidays", params={"start": "2027-05-27T00:00:00", "end": "2027-05-28T00:00:00"}).json()["days"]
    assert [(day["kind"], day["name"]) for day in days] == [
        ("school", "Pfingstferien"), ("public", "Fronleichnam"), ("school", "Schulfrei")]


def test_failing_fetch_keeps_public_days(client, monkeypatch, tmp_path):
    monkeypatch.setenv("GUPPI_DATA_DIR", str(tmp_path))

    def down(state, year):
        raise OSError("down")

    monkeypatch.setattr(school_holidays, "fetch_year", down)
    settings_service.set("holiday_state", "DE-BY")
    answer = client.get("/api/holidays", params=NOVEMBER).json()
    assert answer["school_unavailable"] is True
    assert any(day["name"] == "Allerheiligen" for day in answer["days"])


def test_range_is_required(client, calls):
    assert client.get("/api/holidays").status_code in (400, 422)


def test_setting_accepts_states_only(client):
    assert client.patch("/api/settings", json={"key": "holiday_state", "value": "XX"}).status_code == 400
    assert client.patch("/api/settings", json={"key": "holiday_state", "value": "DE-BY"}).status_code == 200
    assert settings_service.get("holiday_state") == "DE-BY"
    assert client.patch("/api/settings", json={"key": "holiday_state", "value": ""}).status_code == 200


def test_setting_is_on_the_settings_page(client):
    groups = client.get("/api/settings").json()["groups"]
    fields = {field["key"]: field for group in groups for field in group["fields"]}
    field = fields["holiday_state"]
    assert field["kind"] == "select"
    assert len(field["options"]) == 17  # off + 16 states
    assert "openholidaysapi.org" in field["hint"]


def test_range_is_bounded(client, calls):
    settings_service.set("holiday_state", "DE-BY")
    too_long = client.get("/api/holidays", params={"start": "1900-01-01T00:00:00", "end": "2100-01-01T00:00:00"})
    assert too_long.status_code == 400
    backwards = client.get("/api/holidays", params={"start": "2027-02-01T00:00:00", "end": "0001-01-01T00:00:00"})
    assert backwards.status_code == 400
    assert calls == []
    # A month view and the 14-day agenda stay well inside the bound.
    assert client.get("/api/holidays", params=NOVEMBER).status_code == 200


def test_end_with_a_time_includes_that_day(client, calls):
    settings_service.set("holiday_state", "DE-SN")
    days = client.get("/api/holidays", params={"start": "2027-11-10T00:00:00", "end": "2027-11-17T10:00:00"}).json()["days"]
    assert any(day["start"] == "2027-11-17" and day["kind"] == "public" for day in days)
