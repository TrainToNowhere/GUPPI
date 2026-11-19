"""An item carries the original capture input it was made from."""

from __future__ import annotations

from fastapi.testclient import TestClient

from guppi.db.models import ItemType
from guppi.services import capture as capture_service, items as items_service
from guppi.web.app import create_app


def test_item_detail_carries_the_original_input():
    capture = capture_service.enqueue("morgen Kartons holen")
    item = items_service.create(
        type=ItemType.TASK, title="Kartons holen", source_capture_id=capture.id
    )
    client = TestClient(create_app())
    assert client.get(f"/api/items/{item.id}").json()["raw_input"] == "morgen Kartons holen"
    patched = client.patch(f"/api/items/{item.id}", json={"title": "Kartons"}).json()
    assert patched["raw_input"] == "morgen Kartons holen"


def test_item_without_capture_has_no_raw_input():
    item = items_service.create(type=ItemType.TASK, title="Ohne")
    client = TestClient(create_app())
    assert client.get(f"/api/items/{item.id}").json()["raw_input"] is None


def test_list_payload_does_not_load_the_input():
    capture = capture_service.enqueue("Text")
    items_service.create(type=ItemType.TASK, title="X", source_capture_id=capture.id)
    rows = TestClient(create_app()).get("/api/items", params={"type": "TASK"}).json()["items"]
    assert rows[0]["raw_input"] is None
