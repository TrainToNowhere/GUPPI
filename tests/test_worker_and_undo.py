from conftest import FakeLlmClient

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureStatus, ChatMessage, ItemType
from guppi.llm.client import SchemaValidationFailed
from guppi.llm.schemas import ParsedCommand, ParsedCommands, ParsedItem, ParsedItems, RouterResult
from guppi.services import capture as capture_service
from guppi.services import items as items_service


def test_worker_processes_capture_end_to_end():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=False, question=False)],
            "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")])],
        }
    )
    assert worker.process_one(client) is True
    with session() as s:
        row = s.get(Capture, capture.id)
        assert row.status == CaptureStatus.DONE
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        assert message.summary_json["created"][0]["title"] == "Doku lesen"
    created = items_service.list_active(ItemType.TASK)
    assert created[0].source_capture_id == capture.id
    assert worker.process_one(client) is False  # queue empty


def test_failed_capture_does_not_block_queue_and_can_be_retried():
    bad = capture_service.enqueue("kaputt")
    good = capture_service.enqueue("Notiz: X")
    client = FakeLlmClient(
        {
            "router": [
                SchemaValidationFailed("invalid"),
                RouterResult(new_items=True, commands=False, question=False),
            ],
            "parse_items": [ParsedItems(items=[ParsedItem(type="NOTE", title="X")])],
        }
    )
    assert worker.process_one(client) is True
    assert worker.process_one(client) is True
    with session() as s:
        assert s.get(Capture, bad.id).status == CaptureStatus.FAILED
        assert "invalid" in s.get(Capture, bad.id).error_message
        assert s.get(Capture, good.id).status == CaptureStatus.DONE

    capture_service.retry(bad.id)
    with session() as s:
        row = s.get(Capture, bad.id)
        assert row.status == CaptureStatus.PENDING
        assert row.error_message is None


def test_reset_stale_returns_processing_to_pending():
    capture = capture_service.enqueue("x")
    with session() as s:
        s.get(Capture, capture.id).status = CaptureStatus.PROCESSING
    assert worker.reset_stale() == 1
    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.PENDING


def test_undo_deletes_created_items_and_reverts_commands():
    existing = items_service.create(ItemType.TASK, "Login-Bug fixen")
    capture = capture_service.enqueue("...")
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=True, question=False)],
            "parse_items": [ParsedItems(items=[ParsedItem(type="IDEA", title="Neue Idee")])],
            "parse_commands": [
                ParsedCommands(
                    commands=[
                        ParsedCommand(action="COMPLETE", search_terms=["Login-Bug"], reason="Erledigt.")
                    ]
                )
            ],
        }
    )
    worker.process_one(client)
    assert items_service.get(existing.id).done is True
    with session() as s:
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        message_id = message.id
        created_id = message.summary_json["created"][0]["id"]

    assert capture_service.undo(message_id) is True
    assert items_service.get(created_id) is None  # permanently deleted
    reverted = items_service.get(existing.id)
    assert reverted.done is False and reverted.done_at is None
    assert capture_service.undo(message_id) is False  # idempotent


def test_undo_entry_removes_one_created_item_and_keeps_the_rest():
    capture = capture_service.enqueue("zwei ideen")
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=False, question=False)],
            "parse_items": [
                ParsedItems(
                    items=[
                        ParsedItem(type="IDEA", title="Erste Idee"),
                        ParsedItem(type="IDEA", title="Zweite Idee"),
                    ]
                )
            ],
        }
    )
    worker.process_one(client)
    with session() as s:
        message = s.query(ChatMessage).filter_by(capture_id=capture.id).one()
        message_id = message.id
        first, second = (entry["id"] for entry in message.summary_json["created"])

    assert capture_service.undo_entry(message_id, first) is True
    assert items_service.get(first) is None
    assert items_service.get(second) is not None
    with session() as s:
        message = s.get(ChatMessage, message_id)
        assert [entry["id"] for entry in message.summary_json["created"]] == [second]

    # An entry that is not (or no longer) part of the message is refused, so a
    # stale bubble cannot delete something else.
    assert capture_service.undo_entry(message_id, first) is False
    assert capture_service.undo_entry(4711, second) is False


def test_history_pairs_captures_with_messages():
    first = capture_service.enqueue("a")
    client = FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=False, question=False)],
            "parse_items": [ParsedItems(items=[])],
        }
    )
    worker.process_one(client)
    second = capture_service.enqueue("b")
    rows = capture_service.history()
    assert [c.id for c, _ in rows] == [first.id, second.id]
    assert rows[0][1] is not None and rows[1][1] is None
