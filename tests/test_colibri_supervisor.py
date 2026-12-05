"""colibri gets its graphics card back by itself (E146).

When the Vulkan device is lost, colibri keeps answering on the CPU — every
capture four times slower, and nothing says so. The supervisor that starts
colibri watches its log for that line and restarts it, once nobody is being
served (or after a bounded wait), and gives up after a few restarts an hour so
a card that keeps failing does not turn into a restart loop.
"""

from __future__ import annotations

from guppi.llm import colibri_supervisor as sup


class FakeProcess:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def _supervisor(tmp_path, idle=lambda: True):
    log = tmp_path / "colibri.log"
    processes, stops = [], []

    def popen(command, **kwargs):
        process = FakeProcess()
        processes.append(process)
        return process

    def stop(command, **kwargs):
        stops.append(command)
        processes[-1].code = 0  # `coli stop` ends the server

    clock = Clock()
    supervisor = sup.Supervisor(["coli", "serve"], ["coli", "stop"], log, idle=idle, popen=popen, run=stop,
                                clock=clock)
    supervisor.start()
    return supervisor, log, processes, stops, clock


def _write(log, text):
    with log.open("a") as handle:
        handle.write(text)


def test_a_healthy_colibri_is_left_alone(tmp_path):
    supervisor, log, processes, stops, _ = _supervisor(tmp_path)
    _write(log, "[VK] tier qwen36: on\n")

    assert supervisor.step()

    assert stops == [] and len(processes) == 1


def test_a_lost_device_restarts_colibri_once_it_is_idle(tmp_path):
    supervisor, log, processes, stops, _ = _supervisor(tmp_path)
    _write(log, "[VK] qwen36 chain: the device was lost; rebuilding the state of 434 positions on the CPU\n")

    assert supervisor.step()

    assert stops == [["coli", "stop"]]
    assert len(processes) == 2 and processes[-1].poll() is None
    assert "restarted" in log.read_text()


def test_a_busy_colibri_finishes_its_request_first(tmp_path):
    busy = {"value": True}
    supervisor, log, processes, stops, clock = _supervisor(tmp_path, idle=lambda: not busy["value"])
    _write(log, "the device was lost\n")

    supervisor.step()
    assert stops == []  # a capture is still being answered (on the CPU)

    busy["value"] = False
    supervisor.step()
    assert len(stops) == 1


def test_a_request_that_never_ends_does_not_keep_the_cpu_forever(tmp_path):
    supervisor, log, processes, stops, clock = _supervisor(tmp_path, idle=lambda: False)
    _write(log, "the device was lost\n")
    supervisor.step()

    clock.now = sup.IDLE_WAIT_SECONDS
    supervisor.step()

    assert len(stops) == 1


def test_the_old_line_does_not_restart_the_new_colibri(tmp_path):
    supervisor, log, processes, stops, _ = _supervisor(tmp_path)
    _write(log, "the device was lost\n")
    supervisor.step()

    supervisor.step()
    supervisor.step()

    assert len(stops) == 1


def test_a_card_that_keeps_failing_is_given_up_on(tmp_path):
    supervisor, log, processes, stops, clock = _supervisor(tmp_path)
    for _ in range(sup.MAX_RESTARTS + 2):
        _write(log, "the device was lost\n")
        supervisor.step()
        clock.now += 60

    assert len(stops) == sup.MAX_RESTARTS
    assert "giving up" in log.read_text()


def test_restarts_are_counted_per_hour(tmp_path):
    supervisor, log, processes, stops, clock = _supervisor(tmp_path)
    for _ in range(sup.MAX_RESTARTS + 1):
        _write(log, "the device was lost\n")
        supervisor.step()
        clock.now += sup.RESTART_WINDOW_SECONDS

    assert len(stops) == sup.MAX_RESTARTS + 1


def test_supervision_ends_with_colibri(tmp_path):
    """`make colibri-stop` (or a crash colibri's own gateway did not survive)
    ends the server; the supervisor goes with it instead of starting it again."""
    supervisor, log, processes, stops, _ = _supervisor(tmp_path)
    processes[-1].code = 0

    assert not supervisor.step()
    assert stops == []


def test_the_serve_command_is_not_in_the_supervisor_s_arguments(monkeypatch, tmp_path):
    """`coli stop` stops every process whose arguments read `coli serve` — the
    supervisor too, when the command was passed as arguments (seen live)."""
    seen = {}

    class Recording(sup.Supervisor):
        def serve(self):
            seen["command"] = self.command
            return 0

    monkeypatch.setattr(sup, "Supervisor", Recording)
    monkeypatch.setenv(sup.SERVE_ENV, 'env A=1 "/x/coli" serve --model /m --cap 16')

    sup.main(["--log", str(tmp_path / "c.log"), "--url", "http://127.0.0.1:8000/v1", "--stop", "coli stop"])

    assert seen["command"] == ["env", "A=1", "/x/coli", "serve", "--model", "/m", "--cap", "16"]


def test_a_log_that_was_emptied_is_read_from_its_start(tmp_path):
    """Something truncated the log (a hand start with `> colibri_web.log`): the
    offset lies past its end, and a later loss must still be seen."""
    supervisor, log, processes, stops, _ = _supervisor(tmp_path)
    _write(log, "x" * 500 + "\n")
    supervisor.step()

    log.write_text("the device was lost\n")
    supervisor.step()

    assert len(stops) == 1
