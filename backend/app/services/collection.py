"""Collection workflow: discover -> de-duplicate -> fetch details -> insert.

Each source runs as an independent asyncio task with its own DB session, and
`asyncio.gather(..., return_exceptions=True)` guarantees that one failing source
cannot cancel the others.
"""

import asyncio
from dataclasses import asdict, dataclass

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collectors.base import BaseCollector, CollectedArticle, DiscoveredItem
from app.collectors.http import HttpClient
from app.collectors.normalize import (
    canonicalize_url,
    clean_text,
    content_hash,
    detect_language,
)
from app.collectors.registry import SourceSpec
from app.core.logging import get_logger
from app.models import Article, ProcessingStatus, Source
from app.services.runs import RunRecorder

log = get_logger(__name__)


@dataclass
class SourceResult:
    slug: str
    discovered: int = 0
    inserted: int = 0
    duplicates: int = 0
    errors: int = 0
    status: str = "ok"


async def collect_all(
    sessionmaker: async_sessionmaker[AsyncSession],
    http: HttpClient,
    specs: list[SourceSpec],
    run: RunRecorder,
    max_items: int,
    lead_chars: int,
) -> dict[int, str]:
    """Collect from every source concurrently.

    Returns {article_id: lead_text} for newly inserted articles. The lead text is
    kept in memory only, so the AI step can use it without storing article bodies.
    """
    async with sessionmaker() as session:
        rows = await session.execute(select(Source.slug, Source.id, Source.enabled))
        source_ids = {slug: sid for slug, sid, enabled in rows if enabled}

    tasks = [
        collect_source(
            sessionmaker, spec.collector(http, max_items, lead_chars), source_ids[spec.slug], run
        )
        for spec in specs
        if spec.slug in source_ids
    ]
    outcomes = await asyncio.gather(*tasks, return_exceptions=True)

    leads: dict[int, str] = {}
    for spec, outcome in zip([s for s in specs if s.slug in source_ids], outcomes, strict=True):
        if isinstance(outcome, BaseException):  # defensive: collect_source handles its own errors
            run.error("source", outcome, source_slug=spec.slug)
            run.details[spec.slug] = asdict(SourceResult(spec.slug, errors=1, status="failed"))
            continue
        result, source_leads = outcome
        leads.update(source_leads)
        run.details[spec.slug] = asdict(result)
        run.add(
            discovered=result.discovered, inserted=result.inserted, duplicates=result.duplicates
        )
    return leads


async def collect_source(
    sessionmaker: async_sessionmaker[AsyncSession],
    collector: BaseCollector,
    source_id: int,
    run: RunRecorder,
) -> tuple[SourceResult, dict[int, str]]:
    result = SourceResult(collector.slug)
    leads: dict[int, str] = {}
    try:
        items = await collector.discover()
    except Exception as exc:  # isolate: record and move on to other sources
        run.error("discover", exc, source_slug=collector.slug)
        result.errors, result.status = 1, "failed"
        return result, leads

    result.discovered = len(items)
    by_canonical: dict[str, DiscoveredItem] = {}
    for item in items:
        by_canonical.setdefault(canonicalize_url(item.url), item)

    # Dedup before fetching: only new URLs cost a request to the publisher.
    async with sessionmaker() as session:
        existing = set(
            (
                await session.scalars(
                    select(Article.canonical_url).where(
                        Article.canonical_url.in_(list(by_canonical))
                    )
                )
            ).all()
        )
    new_items = {c: i for c, i in by_canonical.items() if c not in existing}
    result.duplicates = len(items) - len(new_items)

    # Pages are fetched concurrently with no DB connection held; the HttpClient
    # enforces per-host pacing.
    details = await asyncio.gather(
        *(collector.fetch_detail(item) for item in new_items.values()), return_exceptions=True
    )
    async with sessionmaker() as session:
        for canonical, detail in zip(new_items, details, strict=True):
            if isinstance(detail, BaseException):
                run.error(
                    "detail", detail, source_slug=collector.slug, url=new_items[canonical].url
                )
                result.errors += 1
                continue
            try:
                # SAVEPOINT: a bad row rolls back alone, not the whole source batch.
                async with session.begin_nested():
                    article_id = await insert_article(session, source_id, canonical, detail)
            except Exception as exc:
                run.error("insert", exc, source_slug=collector.slug, url=detail.url)
                result.errors += 1
                continue
            if article_id is None:
                result.duplicates += 1
            else:
                result.inserted += 1
                leads[article_id] = detail.lead_text
        await session.commit()

    if result.errors and not result.inserted and not result.duplicates:
        result.status = "failed"
    elif result.errors:
        result.status = "partial"
    log.info("collector.finished", **asdict(result))
    return result, leads


async def insert_article(
    session: AsyncSession, source_id: int, canonical: str, art: CollectedArticle
) -> int | None:
    """Idempotent insert. Returns the new id, or None if it already existed
    (same canonical URL or same content hash)."""
    title = clean_text(art.title)
    if not title:
        raise ValueError("Empty title")
    language = detect_language(f"{title} {art.excerpt or ''} {art.lead_text[:300]}")
    stmt = (
        insert(Article)
        .values(
            source_id=source_id,
            title=title,
            url=art.url,
            canonical_url=canonical,
            content_hash=content_hash(title, art.published_at, art.excerpt or art.lead_text),
            excerpt=art.excerpt,
            language=language,
            original_category=(art.category or None) and art.category[:128],
            published_at=art.published_at,
            processing_status=ProcessingStatus.PENDING,
            processing_attempts=0,
        )
        .on_conflict_do_nothing()
        .returning(Article.id)
    )
    return (await session.execute(stmt)).scalar_one_or_none()
