"""Starts colibri and restarts it when its graphics card drops out (E146).

On a 4 GB card a long prompt can make colibri's Vulkan device "lost"; colibri
then answers on the CPU until it is restarted — every capture about four times
slower, and nothing in GUPPI says so. colibri's own gateway restarts an engine
that died, not one that lost its card. This supervisor runs `coli serve` as its
child (`make colibri-start` starts it), reads the log colibri writes, and on
"the device was lost" restarts it:

- once colibri serves nobody (`/health`), so the capture being answered on the
  CPU is not cut off — or after IDLE_WAIT_SECONDS, when that never comes (a long Ask on the CPU);
- at most MAX_RESTARTS times an hour; a card that keeps failing is given up on
  (colibri stays on the CPU, the log says so) instead of a restart loop.

When colibri ends for any other reason (`make colibri-stop`, a crash), the
supervisor ends with it.

Usage: COLIBRI_SERVE_COMMAND="coli serve …" python -m guppi.llm.colibri_supervisor --log FILE --url URL --stop "CMD"

The serve command comes in the environment, not the arguments: `coli stop` stops
every process whose arguments read `coli serve`, and would take the supervisor
with it (seen live, 2026-12-02).
"""

from __future__ import annotations

import argparse
import os
import shlex
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

LOST = "the device was lost"
SERVE_ENV = "COLIBRI_SERVE_COMMAND"
POLL_SECONDS = 5.0
# On the CPU a long Ask prompt takes longer than any wait (E147: 709 s, then cut anyway), and colibri's queue
# times out what waits behind it after 300 s. A capture's prompt finishes on the CPU within about a minute.
IDLE_WAIT_SECONDS = 120.0
MAX_RESTARTS = 3
RESTART_WINDOW_SECONDS = 3600.0
STOP_TIMEOUT_SECONDS = 60.0


class Supervisor:
    def __init__(self, command, stop_command, log_path: Path, idle, *, popen=subprocess.Popen, run=subprocess.run,
                 clock=time.monotonic):
        self.command, self.stop_command, self.log_path = list(command), list(stop_command), Path(log_path)
        self.idle, self.popen, self.run, self.clock = idle, popen, run, clock
        self.process = None
        self.offset = 0
        self.lost_at: float | None = None
        self.restarts: list[float] = []
        self.gave_up = False

    def start(self, fresh: bool = True) -> None:
        """colibri with its output into the log; a restart appends to it."""
        with self.log_path.open("w" if fresh else "a") as log:
            self.offset = log.tell()
            self.process = self.popen(self.command, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)

    def _note(self, text: str) -> None:
        with self.log_path.open("a") as log:
            log.write(f"[supervisor {datetime.now():%H:%M:%S}] {text}\n")
            self.offset = log.tell()

    def _lost(self) -> bool:
        """Whether the log says the device was lost since it was last read."""
        try:
            with self.log_path.open("rb") as log:
                if log.seek(0, 2) < self.offset:  # emptied or replaced: read it from its start
                    self.offset = 0
                log.seek(self.offset)
                text = log.read().decode("utf-8", "replace")
                self.offset = log.tell()
        except OSError:
            return False
        return LOST in text

    def step(self) -> bool:
        """One look. False when colibri has ended and supervision with it."""
        if self.process.poll() is not None:
            return False
        if self.gave_up:
            return True
        if self.lost_at is None and self._lost():
            self.lost_at = self.clock()
        if self.lost_at is not None and (self.idle() or self.clock() - self.lost_at >= IDLE_WAIT_SECONDS):
            self.restart()
        return True

    def restart(self) -> None:
        now = self.clock()
        self.restarts = [at for at in self.restarts if now - at < RESTART_WINDOW_SECONDS]
        if len(self.restarts) >= MAX_RESTARTS:
            self.gave_up = True
            self._note(f"the graphics card was lost {MAX_RESTARTS + 1} times within an hour; giving up, "
                       "colibri stays on the CPU until it is restarted by hand")
            return
        self.restarts.append(now)
        self.lost_at = None
        self.run(self.stop_command, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            self.process.wait(timeout=STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self._note("the graphics card was lost; colibri restarted to get it back")
        self.start(fresh=False)

    def serve(self) -> int:
        self.start()
        try:
            while self.step():
                time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            self.run(self.stop_command, check=False)
        return self.process.wait() or 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--log", required=True, type=Path)
    parser.add_argument("--url", required=True, help="colibri's base URL (…/v1), for /health")
    parser.add_argument("--stop", required=True, help="the command that stops colibri")
    args = parser.parse_args(argv)
    command = shlex.split(os.environ.get(SERVE_ENV, ""))
    if not command:
        parser.error(f"{SERVE_ENV} (the command that starts colibri) is missing")
    from guppi.llm.colibri import _idle

    url = args.url.rstrip("/")
    return Supervisor(command, shlex.split(args.stop), args.log, lambda: _idle(url)).serve()


if __name__ == "__main__":
    sys.exit(main())
