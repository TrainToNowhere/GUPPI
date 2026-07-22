"""The outbox lock and the hand-over it enables."""

import asyncio

import pytest

from workplanner import worker
from workplanner.db.models import CaptureMode, CaptureStatus
from workplanner.llm.schemas import ParsedItem, ParsedItems, RouterResult
from workplanner.services import capture as capture_service
from workplanner.worker_lock import WorkerLock
from conftest import FakeLlmClient


@pytest.fixture
def lock_path(tmp_path):
    return tmp_path / "worker.lock"


# --- the lock itself ------------------------------------------------------


def test_second_acquire_fails_while_the_first_holds_it(lock_path):
    first, second = WorkerLock(lock_path), WorkerLock(lock_path)
    assert first.acquire() is True
    assert second.acquire() is False
    assert first.held and not second.held
    first.release()


def test_the_lock_is_free_again_after_release(lock_path):
    first, second = WorkerLock(lock_path), WorkerLock(lock_path)
    first.acquire()
    first.release()
    assert first.held is False
    assert second.acquire() is True
    second.release()


def test_acquire_is_idempotent_for_the_holder(lock_path):
    lock = WorkerLock(lock_path)
    assert lock.acquire() is True
    assert lock.acquire() is True
    lock.release()
    assert lock.held is False


def test_release_without_acquire_is_harmless(lock_path):
    WorkerLock(lock_path).release()


def test_context_manager_releases(lock_path):
    with WorkerLock(lock_path) as lock:
        assert lock.held
    assert WorkerLock(lock_path).acquire() is True


def test_a_crashed_holder_does_not_leave_the_lock_stuck(lock_path):
    """The kernel drops the lock when the fd goes away, so no PID cleanup is
    needed — this is why the lock is not a pid file."""
    import os

    crashed = WorkerLock(lock_path)
    crashed.acquire()
    os.close(crashed._fd)  # simulate the process dying without release()
    crashed._fd = None

    assert WorkerLock(lock_path).acquire() is True


# --- the worker loop ------------------------------------------------------


def _capture_client() -> FakeLlmClient:
    return FakeLlmClient(
        {
            "router": [RouterResult(new_items=True, commands=False, question=False)],
            "parse_items": [ParsedItems(items=[ParsedItem(type="TASK", title="Milch kaufen")])],
        }
    )


async def _run_briefly(coro_factory, seconds: float = 0.35):
    task = asyncio.create_task(coro_factory())
    await asyncio.sleep(seconds)
    task.cancel()
    try:
        await task
    except asyncio.CancelledError:
        pass


@pytest.mark.asyncio
async def test_worker_processes_when_it_gets_the_lock(lock_path):
    capture_service.enqueue("Milch kaufen", CaptureMode.CAPTURE)
    lock = WorkerLock(lock_path)

    await _run_briefly(lambda: worker.run(_capture_client(), lock=lock))

    assert capture_service.history()[0][0].status == CaptureStatus.DONE


@pytest.mark.asyncio
async def test_worker_idles_while_another_instance_holds_the_lock(lock_path):
    capture_service.enqueue("Milch kaufen", CaptureMode.CAPTURE)
    other = WorkerLock(lock_path)
    other.acquire()
    states: list[bool] = []

    async def on_active(active: bool) -> None:
        states.append(active)

    await _run_briefly(lambda: worker.run(_capture_client(), lock=WorkerLock(lock_path), on_active=on_active))

    assert capture_service.history()[0][0].status == CaptureStatus.PENDING
    assert states == [False]
    other.release()


@pytest.mark.asyncio
async def test_worker_takes_over_once_the_holder_exits(lock_path, monkeypatch):
    monkeypatch.setattr(worker, "LOCK_RETRY_SECONDS", 0.05)
    capture_service.enqueue("Milch kaufen", CaptureMode.CAPTURE)
    other = WorkerLock(lock_path)
    other.acquire()
    states: list[bool] = []

    async def on_active(active: bool) -> None:
        states.append(active)

    async def run_and_hand_over() -> None:
        task = asyncio.create_task(
            worker.run(_capture_client(), lock=WorkerLock(lock_path), on_active=on_active)
        )
        await asyncio.sleep(0.15)
        assert capture_service.history()[0][0].status == CaptureStatus.PENDING
        other.release()  # the "other instance" quits
        await asyncio.sleep(0.4)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    await run_and_hand_over()

    assert states == [False, True]
    assert capture_service.history()[0][0].status == CaptureStatus.DONE


@pytest.mark.asyncio
async def test_an_idle_worker_does_not_reset_the_holders_rows(lock_path):
    """reset_stale() must run only under the lock — otherwise an instance would
    hand rows the other one is processing right now back to PENDING."""
    capture = capture_service.enqueue("Milch kaufen", CaptureMode.CAPTURE)
    worker._claim_next()  # the holder is working on it → PROCESSING
    other = WorkerLock(lock_path)
    other.acquire()

    await _run_briefly(lambda: worker.run(_capture_client(), lock=WorkerLock(lock_path)))

    from workplanner.db.engine import session
    from workplanner.db.models import Capture

    with session() as s:
        assert s.get(Capture, capture.id).status == CaptureStatus.PROCESSING
    other.release()


@pytest.mark.asyncio
async def test_the_lock_is_released_when_the_worker_stops(lock_path):
    lock = WorkerLock(lock_path)
    await _run_briefly(lambda: worker.run(_capture_client(), lock=lock), seconds=0.1)

    assert lock.held is False
    assert WorkerLock(lock_path).acquire() is True
