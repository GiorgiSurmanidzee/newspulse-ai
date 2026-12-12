"""Alembic migration environment (async, with a Postgres advisory lock).

Safety rules (see docs/deployment.md):
- Only the `deploy` GitHub workflow runs migrations (plus local development).
- A session-level advisory lock serialises concurrent `alembic upgrade` calls: a
  second runner waits, then finds the schema already at head and does nothing.
- Use a *direct* (non-pooled) connection: advisory locks are per-session and do
  not survive PgBouncer transaction pooling.
"""

import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from alembic import context
from app.core.database import to_asyncpg_url
from app.models import Base

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

MIGRATION_LOCK_ID = 726_311_001  # arbitrary constant shared by all migration runners


def _database_url() -> str:
    for var in ("MIGRATION_DATABASE_URL", "DATABASE_URL_RW", "DATABASE_URL"):
        if os.environ.get(var):
            return os.environ[var]
    from app.core.config import get_settings

    return get_settings().database_url.get_secret_value()


def run_migrations_offline() -> None:
    url, _ = to_asyncpg_url(_database_url())
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _do_run_migrations(connection: Connection) -> None:
    connection.execute(text("SELECT pg_advisory_lock(:id)"), {"id": MIGRATION_LOCK_ID})
    connection.commit()
    try:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()
    finally:
        connection.execute(text("SELECT pg_advisory_unlock(:id)"), {"id": MIGRATION_LOCK_ID})
        connection.commit()


async def run_migrations_online() -> None:
    url, connect_args = to_asyncpg_url(_database_url())
    engine = create_async_engine(url, connect_args=connect_args, poolclass=pool.NullPool)
    async with engine.connect() as connection:
        await connection.run_sync(_do_run_migrations)
    await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
