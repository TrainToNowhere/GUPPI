"""Startup time (E176): how long from a cold start until GUPPI answers?

Runs the steps of `guppi.web.main.run` on a copy of the database — without the autostart entry and without the
background runtime (no syncs, no reminders, no chime) — and times each: imports, `init_app` (migrations), `create_app`,
the first answer of /api/health, /api/bootstrap, /api/today, /api/counts. Prints seconds only.
The embedder is not loaded: it would take 1–2 GB beside colibri (E176 measured the API without it).

    .venv/bin/python curious-agent/tools/startup_time.py ~/.local/share/GUPPI /some/workdir [port]

The workdir gets a copy of guppi.db (secrets and syncs blanked) and the vector index; delete it afterwards.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

BLANK = (
    "atlassian_email", "atlassian_token", "atlassian_url", "ics_url", "mail_sync_imap_host", "mail_sync_password",
    "mail_sync_secret", "mail_sync_smtp_host", "openrouter_api_key", "export_dir",
)
OFF = ("mail_sync_enabled", "openrouter_enabled", "autostart")


def _prepare(source: Path, work: Path) -> None:
    work.mkdir(parents=True, exist_ok=True)
    db = work / "guppi.db"
    db.unlink(missing_ok=True)
    # The sqlite3 shell copies from a read-only handle; the copy is the only file written.
    subprocess.run(["sqlite3", "-readonly", str(source / "guppi.db"), f".backup '{db}'"], check=True)
    sql = ";".join(
        [f"update settings set value='' where key='{key}'" for key in BLANK]
        + [f"update settings set value='0' where key='{key}'" for key in OFF]
    )
    subprocess.run(["sqlite3", str(db), sql], check=True)
    for name in ("vector_index.json", "vector_index.npz"):
        if (source / name).exists():
            shutil.copy2(source / name, work / name)
    embedding = work / "embedding"
    if not embedding.exists() and (source / "embedding").exists():
        embedding.symlink_to(source / "embedding")  # model files, only read


def _first_answer(url: str, limit: float = 120.0) -> float:
    start = time.perf_counter()
    while time.perf_counter() - start < limit:
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                response.read()
                return time.perf_counter() - start
        except urllib.error.HTTPError as error:  # an answer, if not a happy one
            print(f"  {url.rsplit('/', 1)[-1] or '/'}: HTTP {error.code}")
            return time.perf_counter() - start
        except OSError:
            time.sleep(0.05)
    return float("nan")


def main(source: str, workdir: str, port: int = 8799) -> None:
    work = Path(workdir).expanduser()
    _prepare(Path(source).expanduser(), work)
    os.environ["GUPPI_DATA_DIR"] = str(work)
    marks: list[tuple[str, float]] = []

    def mark(name: str, since: float) -> float:
        now = time.perf_counter()
        marks.append((name, now - since))
        return now

    t = time.perf_counter()
    from guppi.bootstrap import init_app
    from guppi.web.app import create_app
    import uvicorn

    t = mark("imports", t)
    init_app()
    t = mark("init_app (migrations)", t)
    app = create_app(start_runtime=False)
    t = mark("create_app", t)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    marks.append(("first /api/health", _first_answer(f"{base}/api/health")))
    for path in ("/api/bootstrap", "/", "/api/today", "/api/counts"):
        start = time.perf_counter()
        _first_answer(f"{base}{path}")
        marks.append((f"first {path}", time.perf_counter() - start))
    server.should_exit = True
    for name, seconds in marks:
        print(f"{seconds:7.2f} s  {name}")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 8799)
