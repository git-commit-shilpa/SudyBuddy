"""Alembic migrations: fresh install, adopting a pre-migration database, and schema/model parity."""

import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import create_engine, text

from app import db as appdb
from app.db import Base, migrate


def schema(engine):
    with engine.connect() as c:
        return {r[0] for r in c.execute(text("select name from sqlite_master where type='table'"))}


def test_fresh_database_gets_every_table_and_matches_models():
    eng = create_engine("sqlite://")
    migrate(eng)
    assert {"courses", "materials", "material_units", "generation_jobs", "notes_sets", "note_entries", "quizzes",
            "quiz_questions", "quiz_attempts", "flashcard_decks", "flashcards", "revision_plans", "plan_sessions",
            "settings", "alembic_version"} <= schema(eng)
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], f"models and migrations have drifted: {diff}"  # add a migration if this fails


def test_migrating_twice_is_a_noop():
    eng = create_engine("sqlite://")
    migrate(eng)
    migrate(eng)
    with eng.connect() as c:
        assert c.execute(text("select count(*) from alembic_version")).scalar() == 1


def test_existing_pre_migration_database_is_adopted_with_data_intact_and_backed_up(tmp_path):
    path = tmp_path / "legacy.db"
    legacy = create_engine(f"sqlite:///{path.as_posix()}")
    # A pre-migration database has the 0001 schema and no alembic_version table.
    with legacy.begin() as conn:
        cfg = appdb.alembic_config()
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "0001")
        conn.execute(text("drop table alembic_version"))
    with legacy.begin() as c:
        c.execute(text("insert into courses (name, description, color, exam_date, created_at) "
                       "values ('Biology', 'keep me', 'rose', :d, '2026-01-01 00:00:00')"), {"d": "2030-01-01"})
        c.execute(text("insert into settings (key, value) values ('model', 'llama3.2:3b')"))
    legacy.dispose()

    eng = create_engine(f"sqlite:///{path.as_posix()}")
    migrate(eng)
    with eng.connect() as c:
        assert c.execute(text("select name, description, color from courses")).one() == ("Biology", "keep me", "rose")
        assert c.execute(text("select value from settings where key='model'")).scalar() == "llama3.2:3b"
        head = ScriptDirectory.from_config(appdb.alembic_config()).get_current_head()
        assert c.execute(text("select version_num from alembic_version")).scalar() == head
        cols = {r[1] for r in c.execute(text("pragma table_info(materials)"))}
        assert {"media_total", "media_done"} <= cols  # 0002 applied on top of the adopted baseline
    backups = list(tmp_path.glob("legacy.db.bak-*"))
    assert len(backups) == 1
    assert sqlite3.connect(backups[0]).execute("select count(*) from courses").fetchone() == (1,)
    eng.dispose()
    migrate(create_engine(f"sqlite:///{path.as_posix()}"))  # up to date now: no second backup
    assert len(list(tmp_path.glob("legacy.db.bak-*"))) == 1


def test_upgrade_creates_no_backup_for_new_file_database(tmp_path):
    path = tmp_path / "new.db"
    migrate(create_engine(f"sqlite:///{path.as_posix()}"))
    assert not list(tmp_path.glob("*.bak-*"))


@pytest.mark.parametrize("table", ["courses", "flashcards", "plan_sessions"])
def test_foreign_keys_cascade_after_migration(table):
    eng = create_engine("sqlite://")
    migrate(eng)
    with eng.connect() as c:
        fks = c.execute(text(f"pragma foreign_key_list({table})")).fetchall()
    assert table == "courses" or all(fk[6] == "CASCADE" for fk in fks)
