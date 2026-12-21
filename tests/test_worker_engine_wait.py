"""A capture whose model server cannot be reached waits instead of failing.

On the user's real log (2026-11-25) all five failed captures were of this kind:
the local server stopped, restarting or busy. Three were retried by hand, two
stayed failed. The capture is an outbox entry — it waits for the engine, as
long as nothing of it was written yet (a second run would write it twice).
"""


import pytest
import requests
from conftest import FakeLlmClient

from guppi import worker
from guppi.db.engine import session
from guppi.db.models import Capture, CaptureStatus, ItemType
from guppi.llm.openrouter import EngineUnreachable, OpenRouterClient, OpenRouterError
from guppi.llm.schemas import ParsedItem, ParsedItems
from guppi.services import capture as capture_service
from guppi.services import items as items_service


def _status(capture_id: int) -> tuple[CaptureStatus, str | None]:
    with session() as s:
        row = s.get(Capture, capture_id)
        return row.status, row.error_message


def test_unreachable_engine_puts_the_capture_back_and_says_why():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [EngineUnreachable("ConnectionError: refused")]})
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    status, reason = _status(capture.id)
    assert status == CaptureStatus.PENDING
    assert "refused" in reason


def test_a_builtin_connection_error_counts_as_unreachable():
    # A refused socket below the HTTP clients surfaces as the builtin ConnectionError.
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [ConnectionError("connection refused")]})
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    assert _status(capture.id)[0] == CaptureStatus.PENDING


def test_the_waiting_capture_is_processed_once_the_engine_is_back():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient(
        {
            "parse_items": [
                EngineUnreachable("HTTP 503"),
                ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")]),
            ]
        }
    )
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    assert worker.process_one(client) is True
    assert _status(capture.id) == (CaptureStatus.DONE, None)
    assert [item.title for item in items_service.list_active(ItemType.TASK)] == ["Doku lesen"]


def test_a_capture_that_already_wrote_fails_as_before():
    # The entry is written, then the command call finds the server gone. A
    # second run would create the entry again — this one is for the user.
    capture = capture_service.enqueue("Doku lesen, und das Login ist erledigt")
    client = FakeLlmClient(
        {
            "parse_items": [
                ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")], changes_existing=True)
            ],
            "parse_commands": [EngineUnreachable("ConnectionError: refused")],
        }
    )
    assert worker.process_one(client) is True
    status, reason = _status(capture.id)
    assert status == CaptureStatus.FAILED
    assert "refused" in reason


def test_other_errors_still_fail_at_once():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [OpenRouterError("HTTP 400: unknown model")]})
    assert worker.process_one(client) is True
    assert _status(capture.id)[0] == CaptureStatus.FAILED


def test_the_queue_keeps_its_order_while_waiting():
    # The second capture may refer to what the first one creates; it does not
    # overtake it.
    first = capture_service.enqueue("Aufgabe: Doku lesen")
    second = capture_service.enqueue("Doku lesen ist erledigt")
    client = FakeLlmClient(
        {
            "parse_items": [
                EngineUnreachable("HTTP 429"),
                ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")]),
            ]
        }
    )
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    assert worker.process_one(client) is True
    assert _status(first.id)[0] == CaptureStatus.DONE
    assert _status(second.id)[0] == CaptureStatus.PENDING


def test_wait_grows_and_stays_bounded():
    delays = [worker.engine_wait_seconds(streak) for streak in range(1, 12)]
    assert delays == sorted(delays)
    assert delays[0] == 5
    assert delays[-1] == 60


def test_an_unrelated_entry_change_during_the_attempt_is_taken_as_written():
    # The check is deliberately coarse: anything written meanwhile (a sync, a
    # click) stops the automatic run, and the user decides as before.
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    other = items_service.create(ItemType.NOTE, "Fremd")

    class Writes(FakeLlmClient):
        def structured(self, feature, system, user, schema, model):
            items_service.update(other.id, title="Fremd geändert")
            raise EngineUnreachable("ConnectionError: refused")

    assert worker.process_one(Writes({})) is True
    assert _status(capture.id)[0] == CaptureStatus.FAILED


# --- the client side: which HTTP failures mean "not there" -----------------


class _Response:
    def __init__(self, status_code: int, text: str = ""):
        self.status_code = status_code
        self.text = text


@pytest.mark.parametrize("status", [429, 502, 503])
def test_busy_or_gone_answers_are_unreachable(status):
    with pytest.raises(EngineUnreachable):
        OpenRouterClient("key", "model")._checked(_Response(status, "busy"))


@pytest.mark.parametrize("status", [400, 401, 404, 500])
def test_other_answers_are_plain_errors(status):
    with pytest.raises(OpenRouterError) as caught:
        OpenRouterClient("key", "model")._checked(_Response(status, "nope"))
    assert not isinstance(caught.value, EngineUnreachable)


def test_refused_connection_is_unreachable(monkeypatch):
    def refuse(*args, **kwargs):
        raise requests.ConnectionError("refused")

    monkeypatch.setattr(requests, "post", refuse)
    client = OpenRouterClient("key", "model")
    with pytest.raises(EngineUnreachable):
        client._post({})
    with pytest.raises(EngineUnreachable):
        client._read_stream({}, None)


def test_a_certificate_problem_is_not_waited_for(monkeypatch):
    def bad_certificate(*args, **kwargs):
        raise requests.exceptions.SSLError("certificate verify failed")

    monkeypatch.setattr(requests, "post", bad_certificate)
    with pytest.raises(OpenRouterError) as caught:
        OpenRouterClient("key", "model")._post({})
    assert not isinstance(caught.value, EngineUnreachable)


def test_a_stream_cut_off_midway_is_unreachable(monkeypatch):
    class Cut:
        status_code = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def iter_lines(self):
            yield b'data: {"choices":[{"delta":{"content":"Hal"}}]}'
            raise requests.exceptions.ChunkedEncodingError("connection broken")

    monkeypatch.setattr(requests, "post", lambda *a, **k: Cut())
    with pytest.raises(EngineUnreachable):
        OpenRouterClient("key", "model")._read_stream({}, None)


# --- the loop: waits, says so once, and goes on ----------------------------


@pytest.mark.asyncio
async def test_the_loop_says_once_that_it_waits_and_processes_afterwards(tmp_path, monkeypatch):
    import asyncio

    from guppi.worker_lock import WorkerLock

    monkeypatch.setattr(worker, "engine_wait_seconds", lambda streak: 0.02)
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient(
        {
            "parse_items": [
                EngineUnreachable("refused"),
                EngineUnreachable("refused"),
                EngineUnreachable("refused"),
                ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")]),
            ]
        }
    )
    notices: list[str] = []

    async def on_waiting() -> None:
        notices.append("waiting")

    task = asyncio.create_task(
        worker.run(client, lock=WorkerLock(tmp_path / "worker.lock"), on_waiting=on_waiting)
    )
    await asyncio.sleep(0.4)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass

    assert notices == ["waiting"]
    assert _status(capture.id) == (CaptureStatus.DONE, None)


# --- review of E79 (2026-11-26) ---------------------------------------------


def test_a_lookup_without_a_model_is_not_held_up_by_a_waiting_capture():
    # "Which tasks are open?" is answered from the database; a server that is
    # down is no reason to keep it waiting behind a capture that needs one.
    waiting = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [EngineUnreachable("refused")]})
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    lookup = capture_service.enqueue("Welche Aufgaben sind offen?")
    assert worker.process_one(client) is True
    assert _status(lookup.id)[0] == CaptureStatus.DONE
    assert _status(waiting.id)[0] == CaptureStatus.PENDING


def test_a_capture_that_needs_the_model_does_not_overtake_a_waiting_one():
    waiting = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [EngineUnreachable("refused"), EngineUnreachable("refused")]})
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    later = capture_service.enqueue("Notiz: X")
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)  # the waiting one is tried again, not the later one
    assert _status(later.id) == (CaptureStatus.PENDING, None)
    assert "refused" in _status(waiting.id)[1]


@pytest.fixture(autouse=True)
def _no_wait_from_another_test():
    worker._waiting_since.clear()
    yield
    worker._waiting_since.clear()


def test_a_capture_waiting_too_long_fails_as_before():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [EngineUnreachable("refused"), EngineUnreachable("refused")]})
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    worker._waiting_since[capture.id] -= worker.ENGINE_WAIT_LIMIT
    assert worker.process_one(client) is True
    assert _status(capture.id)[0] == CaptureStatus.FAILED
    assert capture.id not in worker._waiting_since


def test_an_old_capture_retried_by_hand_waits_for_a_loading_engine():
    # 2026-12-03: capture 164 (from the evening before) was retried at 06:30 while colibri
    # was still loading after a boot, and failed at once: the window counted from its birth.
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    with session() as s:
        row = s.get(Capture, capture.id)
        row.created_at -= worker.ENGINE_WAIT_LIMIT * 2
        row.status = CaptureStatus.FAILED
    capture_service.retry(capture.id)
    client = FakeLlmClient({"parse_items": [EngineUnreachable("colibri names no model yet")]})
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    assert _status(capture.id)[0] == CaptureStatus.PENDING


def test_a_finished_wait_is_forgotten():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient(
        {"parse_items": [EngineUnreachable("HTTP 503"), ParsedItems(items=[ParsedItem(type="TASK", title="Doku lesen")])]}
    )
    with pytest.raises(worker.EngineWaiting):
        worker.process_one(client)
    assert worker.process_one(client) is True
    assert capture.id not in worker._waiting_since


def test_a_failing_write_check_counts_as_written(monkeypatch):
    def broken(started):
        raise RuntimeError("database locked")

    monkeypatch.setattr(worker, "_wrote_since", broken)
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [EngineUnreachable("refused")]})
    assert worker.process_one(client) is True
    assert _status(capture.id)[0] == CaptureStatus.FAILED


def test_a_crash_while_retrying_forgets_the_old_reason():
    capture = capture_service.enqueue("Aufgabe: Doku lesen")
    with session() as s:
        row = s.get(Capture, capture.id)
        row.status = CaptureStatus.PROCESSING
        row.error_message = "EngineUnreachable: refused"
    worker.reset_stale()
    assert _status(capture.id) == (CaptureStatus.PENDING, None)


def test_waiting_for_a_sleeping_model_server_is_no_warning(caplog):
    """#1733: colibri sleeps after 15 idle minutes, so the first capture after a pause always waits for it to wake.
    A normal moment is an info line, not a warning."""
    import logging

    capture_service.enqueue("Aufgabe: Doku lesen")
    client = FakeLlmClient({"parse_items": [EngineUnreachable("colibri names no model yet")]})

    with caplog.at_level(logging.INFO, logger="guppi.worker"), pytest.raises(worker.EngineWaiting):
        worker.process_one(client)

    waits = [record for record in caplog.records if "waits for its model server" in record.getMessage()]
    assert waits and all(record.levelno == logging.INFO for record in waits)
