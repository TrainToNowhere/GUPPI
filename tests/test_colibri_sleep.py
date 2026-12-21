"""colibri sleeps after 15 idle minutes and wakes for the next job (#1733, the user 2026-12-09).

Measured first (E196): asleep it frees 18 GB; waking until it answers takes 15 s, the first request after it about
5 s more than warm.
"""

from __future__ import annotations

import pytest

from guppi.llm import colibri, colibri_sleep
from guppi.llm.openrouter import EngineUnreachable

T0 = 1000.0


@pytest.fixture
def make(monkeypatch, tmp_path):
    """The make targets as calls, a repo with a Makefile, colibri at its default address."""
    calls = []
    (tmp_path / "Makefile").write_text("")
    monkeypatch.setattr(colibri_sleep, "REPO", tmp_path)
    monkeypatch.setattr(colibri_sleep, "_make", lambda target, wait: calls.append(target))
    monkeypatch.setattr(colibri, "base_url", lambda: colibri.DEFAULT_BASE_URL)
    monkeypatch.setattr(colibri_sleep, "_last_use", T0)
    monkeypatch.setattr(colibri_sleep, "_last_wake", None)
    return calls


def _answers(monkeypatch, idle=True):
    monkeypatch.setattr(colibri_sleep, "_served", lambda: True)
    monkeypatch.setattr(colibri, "_idle", lambda base: idle)


def test_fifteen_idle_minutes_put_it_to_sleep(make, monkeypatch):
    _answers(monkeypatch)

    assert colibri_sleep.sleep_if_idle(T0 + 14 * 60) is False
    assert colibri_sleep.sleep_if_idle(T0 + 15 * 60) is True
    assert make == ["colibri-stop"]


def test_a_request_starts_the_fifteen_minutes_again(make, monkeypatch):
    _answers(monkeypatch)
    monkeypatch.setattr(colibri_sleep.time, "monotonic", lambda: T0 + 10 * 60)
    colibri_sleep.note_use()

    assert colibri_sleep.sleep_if_idle(T0 + 20 * 60) is False
    assert colibri_sleep.sleep_if_idle(T0 + 25 * 60) is True


def test_it_never_sleeps_while_it_answers_someone(make, monkeypatch):
    _answers(monkeypatch, idle=False)

    assert colibri_sleep.sleep_if_idle(T0 + 60 * 60) is False
    assert make == []


def test_nothing_happens_without_a_local_colibri_of_this_repo(make, monkeypatch, tmp_path):
    _answers(monkeypatch)
    monkeypatch.setattr(colibri, "base_url", lambda: "http://192.168.1.20:8000/v1")
    assert colibri_sleep.sleep_if_idle(T0 + 60 * 60) is False
    colibri_sleep.wake(T0)

    monkeypatch.setattr(colibri, "base_url", lambda: colibri.DEFAULT_BASE_URL)
    (tmp_path / "Makefile").unlink()
    assert colibri_sleep.sleep_if_idle(T0 + 60 * 60) is False
    colibri_sleep.wake(T0)

    assert make == []


def test_a_job_wakes_it_once_a_minute_at_most(make):
    colibri_sleep.wake(T0)
    colibri_sleep.wake(T0 + 30)
    colibri_sleep.wake(T0 + 61)

    assert make == ["colibri-start", "colibri-start"]


def test_background_work_neither_wakes_it_nor_keeps_it_awake(make, monkeypatch):
    _answers(monkeypatch)
    monkeypatch.setattr(colibri_sleep.time, "monotonic", lambda: T0 + 10 * 60)
    with colibri_sleep.background():
        colibri_sleep.note_use()
        colibri_sleep.wake(T0)

    assert make == []
    assert colibri_sleep.sleep_if_idle(T0 + 15 * 60) is True


def test_a_job_finding_no_model_wakes_colibri(make, monkeypatch):
    monkeypatch.setattr(colibri, "served_model", lambda: "")

    with pytest.raises(EngineUnreachable):
        colibri.client().for_model("")

    assert make == ["colibri-start"]


def test_a_job_finding_the_model_counts_as_use(make, monkeypatch):
    monkeypatch.setattr(colibri, "served_model", lambda: "colibri/qwen")
    monkeypatch.setattr(colibri_sleep.time, "monotonic", lambda: T0 + 600)

    colibri.client().for_model("")

    assert colibri_sleep._last_use == T0 + 600


def test_the_chat_input_wakes_a_sleeping_colibri(make, monkeypatch):
    monkeypatch.setattr(colibri_sleep, "_served", lambda: False)

    colibri_sleep.prepare(T0 + 5)

    assert make == ["colibri-start"]


def test_the_chat_input_keeps_an_awake_colibri_awake_without_starting_it(make, monkeypatch):
    _answers(monkeypatch)
    monkeypatch.setattr(colibri_sleep.time, "monotonic", lambda: T0 + 600)

    colibri_sleep.prepare()

    assert make == [] and colibri_sleep._last_use == T0 + 600


def test_the_wake_endpoint(monkeypatch):
    from fastapi.testclient import TestClient

    from guppi.web.app import create_app

    calls = []
    monkeypatch.setattr(colibri, "list_models", lambda: [])
    monkeypatch.setattr(colibri_sleep, "prepare", lambda: calls.append("prepare"))
    with TestClient(create_app()) as client:
        assert client.post("/api/colibri/wake").status_code == 204

    assert calls == ["prepare"]
