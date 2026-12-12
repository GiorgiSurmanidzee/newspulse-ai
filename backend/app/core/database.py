"""Database engine and session management (SQLAlchemy 2.0, asyncio).

Two engines exist:
- the *read* engine (public API) uses the read-only role, so a bug in the API
  can never modify data;
- the *write* engine is used by scheduled jobs and token-protected admin routes.

Engines are created lazily and cached, so importing this module never opens a
connection (important for tests and for CLI commands that only print help).
"""

from collections.abc import AsyncIterator
from functools import lru_cache
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings

_DROP_PARAMS = {"sslmode", "channel_binding"}


def to_asyncpg_url(url: str) -> tuple[str, dict]:
    """Convert a libpq-style URL (as given by Neon) into an asyncpg SQLAlchemy URL.

    asyncpg does not understand `sslmode`/`channel_binding` query parameters, so we
    strip them and translate `sslmode=require` into the `ssl` connect argument.
    """
    parts = urlsplit(url)
    scheme = "postgresql+asyncpg"
    query = dict(parse_qsl(parts.query))
    connect_args: dict = {}
    sslmode = query.get("sslmode")
    if sslmode and sslmode != "disable":
        connect_args["ssl"] = "require"
    clean_query = {k: v for k, v in query.items() if k not in _DROP_PARAMS}
    # PgBouncer (Neon "-pooler" hosts) runs in transaction mode: disable asyncpg's
    # prepared-statement cache, which is per-connection and unsafe behind a pooler.
    if parts.hostname and "-pooler" in parts.hostname:
        connect_args["statement_cache_size"] = 0
        clean_query["prepared_statement_cache_size"] = "0"
    new = urlunsplit((scheme, parts.netloc, parts.path, urlencode(clean_query), parts.fragment))
    return new, connect_args


def _make_engine(url: str, pool_size: int) -> AsyncEngine:
    async_url, connect_args = to_asyncpg_url(url)
    return create_async_engine(
        async_url,
        connect_args=connect_args,
        pool_size=pool_size,
        max_overflow=2,
        pool_pre_ping=True,  # Neon suspends idle computes; re-check stale connections
        pool_recycle=300,
    )


@lru_cache
def get_read_engine() -> AsyncEngine:
    return _make_engine(get_settings().database_url.get_secret_value(), pool_size=5)


@lru_cache
def get_write_engine() -> AsyncEngine:
    return _make_engine(get_settings().write_database_url.get_secret_value(), pool_size=5)


@lru_cache
def read_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_read_engine(), expire_on_commit=False)


@lru_cache
def write_sessionmaker() -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(get_write_engine(), expire_on_commit=False)


async def get_read_session() -> AsyncIterator[AsyncSession]:
    """FastAPI dependency: one read-only session per request.

    This is an *async generator*: code before `yield` runs before the endpoint,
    code after it runs once the response is produced, so the session is always
    closed, even if the endpoint raises.
    """
    async with read_sessionmaker()() as session:
        yield session


async def dispose_engines() -> None:
    for factory in (get_read_engine, get_write_engine):
        if factory.cache_info().currsize:
            await factory().dispose()
            factory.cache_clear()
    read_sessionmaker.cache_clear()
    write_sessionmaker.cache_clear()
