"""The OpenRouter credit snapshot of the statistics page.

A missing key or an unreachable provider must show up as a state, never as a
crash. The period figures are tested in test_stats_period.py.
"""

import pytest

from guppi.services import settings, stats


# --- OpenRouter credit ----------------------------------------------------

def test_without_a_key_the_credit_snapshot_says_so(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "")

    def no_call(*args, **kwargs):
        raise AssertionError("the provider must not be asked without a key")

    monkeypatch.setattr(stats.requests, "get", no_call)

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "no_key"
    assert snapshot.remaining is None


def test_the_credit_is_shown_even_while_the_cloud_is_off(monkeypatch):
    """The switch says whether inputs may leave the machine; the credit is a
    property of the account and stays visible either way."""
    settings.set("openrouter_enabled", "0")
    settings.set("openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(
        stats.requests,
        "get",
        lambda *a, **k: _Response(200, {"data": {"total_credits": 20.0, "total_usage": 5.0}}),
    )

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "ok"
    assert snapshot.remaining == pytest.approx(15.0)


class _Response:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def test_the_remaining_credit_is_total_minus_usage(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "sk-or-test")
    monkeypatch.setattr(
        stats.requests,
        "get",
        lambda *a, **k: _Response(200, {"data": {"total_credits": 50.0, "total_usage": 12.5}}),
    )

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "ok"
    assert snapshot.remaining == pytest.approx(37.5)
    assert snapshot.total == pytest.approx(50.0)
    assert snapshot.used == pytest.approx(12.5)


def test_an_unreachable_provider_is_a_state_not_a_crash(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "sk-or-test")

    def boom(*args, **kwargs):
        raise stats.requests.RequestException("no network")

    monkeypatch.setattr(stats.requests, "get", boom)

    snapshot = stats.credits_snapshot(force=True)

    assert snapshot.state == "error"
    assert snapshot.remaining is None
    assert snapshot.error


def test_the_snapshot_is_cached_but_a_forced_read_asks_again(monkeypatch):
    settings.set("openrouter_enabled", "1")
    settings.set("openrouter_api_key", "sk-or-test")
    calls = []

    def counted(*args, **kwargs):
        calls.append(1)
        return _Response(200, {"data": {"total_credits": 10.0, "total_usage": 0.0}})

    monkeypatch.setattr(stats.requests, "get", counted)

    stats.credits_snapshot(force=True)
    stats.credits_snapshot()  # served from the cache
    stats.credits_snapshot(force=True)

    assert len(calls) == 2


def test_a_new_key_does_not_show_the_old_accounts_credit(monkeypatch):
    settings.set("openrouter_api_key", "sk-or-first")
    seen = []

    def per_key(url, headers=None, **kwargs):
        seen.append(headers["Authorization"])
        total = 10.0 if "first" in headers["Authorization"] else 99.0
        return _Response(200, {"data": {"total_credits": total, "total_usage": 0.0}})

    monkeypatch.setattr(stats.requests, "get", per_key)
    assert stats.credits_snapshot(force=True).total == 10.0

    settings.set("openrouter_api_key", "sk-or-second")
    assert stats.credits_snapshot().total == 99.0  # no force: the key changed
    assert seen == ["Bearer sk-or-first", "Bearer sk-or-second"]
