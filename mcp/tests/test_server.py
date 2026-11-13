import asyncio
import json

import pytest
import respx

from guppi_mcp.client import GuppiClient
from guppi_mcp.config import Config
from guppi_mcp.server import WRITE, build_server

BASE = "http://127.0.0.1:8765"
READ = {"guppi_search", "guppi_list", "guppi_get", "guppi_today", "guppi_appointments", "guppi_categories"}
EDIT = {"guppi_create", "guppi_update", "guppi_set_done", "guppi_archive", "guppi_restore", "guppi_add_category",
        "guppi_capture"}

ITEM = {"id": 7, "type": "TASK", "title": "Bericht", "due_at": "2026-11-20T14:30", "category": "Arbeit",
        "priority": "HIGH", "tags": ["q4"], "done": False, "notes": "Text"}


@pytest.fixture
def server():
    return build_server(GuppiClient(Config(BASE)))


def _tools(server):
    return {t.name: t for t in asyncio.run(server.list_tools())}


def _call(server, name, **args):
    content = asyncio.run(server.call_tool(name, args))
    blocks = content[0] if isinstance(content, tuple) else content
    return "".join(getattr(b, "text", "") for b in blocks)


def test_exact_tool_set(server):
    assert set(_tools(server)) == READ | EDIT


def test_no_destructive_tool_names(server):
    for name in _tools(server):
        assert not any(w in name for w in ("delete", "remove", "destroy", "purge"))


def test_edit_tools_are_labelled(server):
    tools = _tools(server)
    for name in EDIT:
        assert tools[name].description.startswith(WRITE)
    for name in READ:
        assert not (tools[name].description or "").startswith(WRITE)


@respx.mock
def test_create_sends_normalised_payload(server):
    route = respx.post(f"{BASE}/api/items").respond(200, json=ITEM)
    out = _call(server, "guppi_create", type="task", title=" Bericht ", due_at="2026-11-20T14:30",
                priority="high", tags=["#q4"], category="Arbeit")
    body = json.loads(route.calls[0].request.content)
    assert body == {"type": "TASK", "title": "Bericht", "due_at": "2026-11-20T14:30", "priority": "HIGH",
                    "tags": ["q4"], "category": "Arbeit"}
    assert "#7 [TASK] Bericht" in out and "fällig 20.11.2026 14:30" in out


@respx.mock
def test_update_sends_only_given_fields_and_empty_clears(server):
    route = respx.patch(f"{BASE}/api/items/7").respond(200, json={**ITEM, "due_at": None})
    _call(server, "guppi_update", item_id=7, due_at="")
    assert json.loads(route.calls[0].request.content) == {"due_at": None}


def test_update_without_fields_sends_nothing(server):
    with respx.mock(assert_all_called=False) as mock:
        route = mock.route().respond(200)
        assert "Nichts zu ändern" in _call(server, "guppi_update", item_id=7)
        assert not route.called


def test_unknown_type_is_reported(server):
    assert _call(server, "guppi_create", type="BUG", title="x").startswith("Fehler: Unbekannte(r) Typ")


@respx.mock
def test_search_lists_hits_with_notes(server):
    respx.get(f"{BASE}/api/search", params={"query": "Bericht", "filter": "open"}).respond(200, json={"items": [ITEM]})
    out = _call(server, "guppi_search", query="Bericht")
    assert "#7 [TASK] Bericht" in out and "    Text" in out


@respx.mock
def test_set_done(server):
    route = respx.post(f"{BASE}/api/items/7/done").respond(200, json={**ITEM, "done": True})
    assert _call(server, "guppi_set_done", item_id=7).startswith("Erledigt: ")
    assert json.loads(route.calls[0].request.content) == {"done": True}


@respx.mock
def test_errors_come_back_as_text(server):
    respx.get(f"{BASE}/api/items/99").respond(404, json={"detail": "item not found"})
    assert _call(server, "guppi_get", item_id=99) == "Fehler: HTTP 404: Nicht gefunden"
