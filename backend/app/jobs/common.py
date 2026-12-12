"""Shared helpers for the scheduled job commands (run by GitHub Actions)."""

import argparse
import asyncio
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.pipeline import ArticleAnalyzer
from app.ai.providers import OpenAICompatibleProvider
from app.collectors.http import HttpClient
from app.collectors.registry import ALLOWED_HOSTS
from app.core.config import Settings, get_settings
from app.core.database import dispose_engines, write_sessionmaker
from app.core.logging import configure_logging, get_logger

log = get_logger(__name__)
BACKEND_DIR = Path(__file__).resolve().parents[2]


class SchemaMismatchError(RuntimeError):
    pass


def base_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--trigger",
        default=os.environ.get("JOB_TRIGGER", "local"),
        choices=["schedule", "manual", "local", "admin"],
        help="What started this run (shown in Automation Logs).",
    )
    return parser


async def assert_schema_current(sessionmaker: async_sessionmaker[AsyncSession]) -> None:
    """Jobs never migrate. They refuse to run against an outdated schema."""
    script = ScriptDirectory.from_config(Config(str(BACKEND_DIR / "alembic.ini")))
    expected = script.get_current_head()
    async with sessionmaker() as session:
        current = (await session.execute(text("SELECT version_num FROM alembic_version"))).scalar()
    if current != expected:
        raise SchemaMismatchError(f"Database schema is at {current}, code expects {expected}")


def make_http(settings: Settings) -> HttpClient:
    return HttpClient(
        ALLOWED_HOSTS,
        settings.user_agent,
        timeout=settings.http_timeout_seconds,
        min_interval=settings.per_host_min_interval_seconds,
    )


def make_llm(settings: Settings) -> OpenAICompatibleProvider | None:
    if not settings.llm_base_url:
        return None
    return OpenAICompatibleProvider(
        settings.llm_base_url,
        settings.llm_model,
        api_key=settings.llm_api_key.get_secret_value() if settings.llm_api_key else None,
        timeout=settings.llm_timeout_seconds,
    )


def make_analyzer(settings: Settings, llm: OpenAICompatibleProvider | None) -> ArticleAnalyzer:
    from app.ai.embeddings import get_embedder

    # With the LLM, its category is the primary label (87% lenient accuracy vs 76% for
    # the embedding prototypes in eval/); without it, the embedding classifier is used.
    return ArticleAnalyzer(
        get_embedder(settings.embedding_model), llm=llm, use_llm_category=llm is not None
    )


def run_job(main: Callable[[Settings, async_sessionmaker[AsyncSession]], Awaitable[int]]) -> None:
    """Configure logging, check the schema, run the async job, exit with its code."""
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.environment != "development")

    async def _runner() -> int:
        sessionmaker = write_sessionmaker()
        try:
            await assert_schema_current(sessionmaker)
            return await main(settings, sessionmaker)
        except SchemaMismatchError as exc:
            log.error("job.schema_mismatch", error=str(exc))
            return 3
        finally:
            await dispose_engines()

    sys.exit(asyncio.run(_runner()))
