from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text
from sqlalchemy.engine import Connection, Engine

logger = logging.getLogger(__name__)

BACKEND_DIR = Path(__file__).resolve().parents[2]
BASELINE_REVISION = "0001_initial"
# Arbitrary constant identifying the migration advisory lock.
MIGRATION_LOCK_KEY = 7_326_118_042


def alembic_config(connection: Connection | None = None) -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    if connection is not None:
        config.attributes["connection"] = connection
    return config


def upgrade_database(engine: Engine) -> None:
    """Bring the database to the latest migration.

    Databases created before Alembic was added (by `create_all` or `schema.sql`) have the
    tables but no `alembic_version`; they are stamped at the baseline first.
    """
    with engine.begin() as connection:
        if connection.dialect.name == "postgresql":
            # Several API replicas may start at once; only one migrates at a time.
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK_KEY})
        tables = set(inspect(connection).get_table_names())
        if "users" in tables and "alembic_version" not in tables:
            _add_legacy_password_hash(connection)
            logger.info("Existing database without migration history: stamping %s", BASELINE_REVISION)
            command.stamp(alembic_config(connection), BASELINE_REVISION)
        command.upgrade(alembic_config(connection), "head")


def _add_legacy_password_hash(connection: Connection) -> None:
    columns = {column["name"] for column in inspect(connection).get_columns("users")}
    if "password_hash" not in columns:
        connection.execute(text("ALTER TABLE users ADD COLUMN password_hash VARCHAR(255)"))
