import httpx
import pytest
import respx

from guppi_mcp.client import GuppiClient, GuppiError, MethodNotAllowedError
from guppi_mcp.config import Config, load_config

BASE = "http://127.0.0.1:8765"


@pytest.fixture
def client():
    return GuppiClient(Config(BASE))


def test_default_url():
    assert load_config({}).base_url == BASE
    assert load_config({"GUPPI_URL": "localhost:9000/"}).base_url == "http://localhost:9000"


@respx.mock
@pytest.mark.parametrize("method", ["DELETE", "PUT", "delete", "HEAD"])
def test_disallowed_methods_make_no_call(client, method):
    route = respx.route().respond(200)
    with pytest.raises(MethodNotAllowedError):
        client.request(method, "/api/items/1")
    assert not route.called


@respx.mock
def test_not_running_is_explained(client):
    respx.get(f"{BASE}/api/today").mock(side_effect=httpx.ConnectError("refused"))
    with pytest.raises(GuppiError, match="nicht erreichbar"):
        client.request("GET", "/api/today")


@respx.mock
def test_validation_detail(client):
    respx.post(f"{BASE}/api/items").respond(
        422, json={"detail": [{"loc": ["body", "title"], "msg": "Field required"}]}
    )
    with pytest.raises(GuppiError, match="title: Field required"):
        client.request("POST", "/api/items", json={})
