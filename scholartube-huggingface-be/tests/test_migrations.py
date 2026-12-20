from __future__ import annotations

from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi.testclient import TestClient

from app.db.base import Base
from app.db.migrate import alembic_config
from app.db.session import engine


def test_single_migration_head() -> None:
    assert len(ScriptDirectory.from_config(alembic_config()).get_heads()) == 1


def test_migrations_match_models(client: TestClient) -> None:
    # The client fixture ran the migrations on startup.
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_type": False})
        differences = [diff for diff in compare_metadata(context, Base.metadata) if diff[0] != "remove_table"]
    assert differences == []
