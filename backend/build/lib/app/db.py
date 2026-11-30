import shutil
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, event, inspect
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import StaticPool

from .config import get_settings


class Base(DeclarativeBase):
    pass


_engine = None
_Session: sessionmaker[Session] | None = None


def init_engine(url: str | None = None):
    """(Re)create the global engine. Tests pass an in-memory URL."""
    global _engine, _Session
    settings = get_settings()
    url = url or settings.db_url
    kwargs: dict = {"connect_args": {"check_same_thread": False}}
    if url.endswith(":memory:") or url == "sqlite://":
        kwargs["poolclass"] = StaticPool
    else:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(url, **kwargs)

    @event.listens_for(_engine, "connect")
    def _pragmas(dbapi_conn, _):  # pragma: no cover - trivial
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.close()

    _Session = sessionmaker(_engine, expire_on_commit=False)
    from . import models  # noqa: F401  (register tables)

    migrate(_engine)
    return _engine


def session_factory() -> sessionmaker[Session]:
    if _Session is None:
        init_engine()
    if _Session is None:  # pragma: no cover - init_engine always sets it
        raise RuntimeError("database not initialised")
    return _Session


def get_db() -> Iterator[Session]:
    with session_factory()() as s:
        yield s


BASELINE_REVISION = "0001"


def alembic_config() -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    return cfg


def migrate(engine) -> None:
    """Bring the database to the latest schema without losing data.

    * brand-new database      -> run all migrations
    * database created before migrations existed (tables but no alembic_version)
                              -> adopt it by stamping the baseline, then upgrade; data is never touched
    * file database with pending migrations -> copy it to `<name>.bak-<timestamp>` first
    """
    cfg = alembic_config()
    head = ScriptDirectory.from_config(cfg).get_current_head()
    with engine.connect() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
        has_tables = "courses" in inspect(conn).get_table_names()
    if current != head and (current is not None or has_tables):
        _backup(engine)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        if current is None and has_tables:
            command.stamp(cfg, BASELINE_REVISION)
        command.upgrade(cfg, "head")


def _backup(engine) -> None:
    db = engine.url.database
    if not db or db == ":memory:" or not Path(db).is_file():
        return
    engine.dispose()
    shutil.copy2(db, f"{db}.bak-{datetime.now():%Y%m%d-%H%M%S}")
