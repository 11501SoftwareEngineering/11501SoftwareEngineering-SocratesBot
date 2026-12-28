"""Switching back to the previous version runs downgrades, so they have to work."""

import asyncio
import uuid
from collections.abc import Iterator

import asyncpg
import pytest
import sqlalchemy as sa
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.operations import Operations
from alembic.script import ScriptDirectory
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import command
from app.core.column_archive import drop_column_keeping_data, restore_dropped_column
from app.core.config import BACKEND_DIR, settings

# The baseline and the language seed before this one have no downgrade.
FIRST_REVERSIBLE = "9dc720796bec"

SCHEMA_SQL = """
SELECT table_name || '.' || column_name || ' ' || data_type || ' ' || is_nullable
    || ' ' || coalesce(column_default, '')
FROM information_schema.columns WHERE table_schema = 'public'
UNION ALL
SELECT conrelid::regclass || ' ' || conname || ' ' || pg_get_constraintdef(oid)
FROM pg_constraint WHERE connamespace = 'public'::regnamespace
UNION ALL
SELECT indexdef FROM pg_indexes WHERE schemaname = 'public'
"""


def _url() -> str:
    return settings.DATABASE_URL.get_secret_value()


async def _fetch(sql: str) -> list[str]:
    connection = await asyncpg.connect(_url().replace("+asyncpg", ""))
    try:
        return sorted(row[0] for row in await connection.fetch(sql))
    finally:
        await connection.close()


@pytest.fixture
def scratch_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    name = f"round_trip_{uuid.uuid4().hex[:10]}"
    asyncio.run(_fetch(f"CREATE DATABASE {name} TEMPLATE template0"))
    with monkeypatch.context() as patch:
        patch.setattr(settings, "POSTGRES_DB", SecretStr(name))
        yield
    asyncio.run(_fetch(f"DROP DATABASE {name} WITH (FORCE)"))


@pytest.mark.integration
def test_every_migration_can_be_undone(scratch_database: None) -> None:
    config = Config(BACKEND_DIR / "alembic.ini")
    config.attributes["configure_logger"] = False
    scripts = list(ScriptDirectory.from_config(config).walk_revisions())[::-1]
    revisions = [script.revision for script in scripts]
    previous = FIRST_REVERSIBLE
    command.upgrade(config, previous)

    for revision in revisions[revisions.index(previous) + 1 :]:
        before = asyncio.run(_fetch(SCHEMA_SQL))
        command.upgrade(config, revision)
        after = asyncio.run(_fetch(SCHEMA_SQL))
        command.downgrade(config, previous)
        assert asyncio.run(_fetch(SCHEMA_SQL)) == before, f"{revision} downgrade"
        command.upgrade(config, revision)
        assert asyncio.run(_fetch(SCHEMA_SQL)) == after, f"{revision} second upgrade"
        previous = revision


@pytest.mark.integration
def test_dropped_column_returns_with_its_data(scratch_database: None) -> None:
    def migrate(connection: sa.Connection) -> list[tuple[int, str]]:
        def run(sql: str) -> sa.CursorResult:
            return connection.execute(sa.text(sql))

        run('CREATE TABLE "order" (id int PRIMARY KEY, note text NOT NULL)')
        run("INSERT INTO \"order\" VALUES (1, 'kept')")
        with Operations.context(MigrationContext.configure(connection)):
            drop_column_keeping_data("order", "note")
            run('INSERT INTO "order" VALUES (2)')
            restore_dropped_column(
                "order", sa.Column("note", sa.Text(), nullable=False, server_default="")
            )
            drop_column_keeping_data("order", "note")
            restore_dropped_column(
                "order", sa.Column("note", sa.Text(), nullable=False, server_default="")
            )
        return [tuple(row) for row in run('SELECT id, note FROM "order" ORDER BY id')]

    async def run() -> list[tuple[int, str]]:
        engine = create_async_engine(_url())
        async with engine.begin() as connection:
            rows = await connection.run_sync(migrate)
        await engine.dispose()
        return rows

    assert asyncio.run(run()) == [(1, "kept"), (2, "")]
