"""Shared pytest fixtures.

Database tests run against a real PostgreSQL (TEST_DATABASE_URL, default: local
`newspulse_test`) migrated with Alembic, the same way production is.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

TEST_DB = os.environ.get("TEST_DATABASE_URL", "postgresql://localhost/newspulse_test")
BACKEND = Path(__file__).resolve().parents[1]

# Must be set before app settings are first read.
os.environ["DATABASE_URL"] = TEST_DB
os.environ["DATABASE_URL_RW"] = TEST_DB
os.environ["ENVIRONMENT"] = "test"
os.environ["CORS_ORIGINS"] = "http://testserver"
os.environ["ADMIN_TOKEN"] = "test-admin-token-123456"
os.environ.pop("LLM_BASE_URL", None)


@pytest.fixture(scope="session")
def migrated_db():
    env = {**os.environ, "MIGRATION_DATABASE_URL": TEST_DB}
    for args in (["downgrade", "base"], ["upgrade", "head"]):
        subprocess.run(
            [sys.executable, "-m", "alembic", *args],
            cwd=BACKEND,
            env=env,
            check=True,
            capture_output=True,
        )
    return TEST_DB


@pytest.fixture
async def sessionmaker(migrated_db):
    from sqlalchemy import text

    from app.core.config import get_settings
    from app.core.database import dispose_engines, write_sessionmaker

    get_settings.cache_clear()
    factory = write_sessionmaker()
    async with factory() as session:
        tables = (
            await session.execute(
                text(
                    "SELECT string_agg(quote_ident(tablename), ', ') FROM pg_tables "
                    "WHERE schemaname='public' AND tablename <> 'alembic_version'"
                )
            )
        ).scalar_one()
        await session.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
        await session.commit()
    yield factory
    await dispose_engines()


@pytest.fixture
async def seeded(sessionmaker):
    from app.services.seed import seed_reference_data

    async with sessionmaker() as session:
        await seed_reference_data(session)
    return sessionmaker


class HashEmbedder:
    """Deterministic, dependency-free stand-in for the ONNX embedder in tests."""

    model_name = "test/hash-embedder"

    def _vec(self, text: str) -> list[float]:
        v = np.zeros(384)
        for word in text.lower().split():
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % 384] += 1
        n = np.linalg.norm(v)
        return (v / n if n else v).tolist()

    def embed_passages(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)

    def embed_queries(self, texts):
        return [self._vec(t) for t in texts]


@pytest.fixture
def embedder():
    return HashEmbedder()
