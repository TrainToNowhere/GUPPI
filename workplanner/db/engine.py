"""Engine/session setup and startup migrations (alembic upgrade head)."""

from __future__ import annotations

from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from workplanner import paths

_engine = None
_session_factory: sessionmaker | None = None


def init_db(url: str | None = None) -> None:
    """Create the engine and bring the schema to head. Call once at startup."""
    global _engine, _session_factory
    url = url or paths.db_url()
    # The outbox worker hits the DB from a thread (asyncio.to_thread), so
    # allow cross-thread connections and wait out short write locks.
    _engine = create_engine(url, connect_args={"check_same_thread": False, "timeout": 30})
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)
    _run_migrations(url)


def _run_migrations(url: str) -> None:
    cfg = Config()
    cfg.set_main_option("script_location", str(paths.PROJECT_ROOT / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")


@contextmanager
def session() -> Session:
    if _session_factory is None:
        raise RuntimeError("init_db() must be called before opening sessions")
    s = _session_factory()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()
