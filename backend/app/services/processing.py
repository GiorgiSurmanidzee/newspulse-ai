"""AI processing state machine for articles.

    pending --claim--> processing --ok--> completed
                           |  \\--error--> failed (retried while attempts < max)
                           \\--runner died--> (stale after N min) -> pending | failed

Claims use `FOR UPDATE SKIP LOCKED`, so two concurrent workers never process the same
article. A crash leaves rows in `processing`; `recover_stale()` (run at the start of
every job) returns them to the queue, or marks them failed once attempts are used up.
"""

import time
from collections.abc import Sequence
from datetime import timedelta

from sqlalchemy import and_, case, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.pipeline import AnalysisError, ArticleAnalyzer, ArticleInput
from app.ai.schemas import AnalysisResult
from app.collectors.base import parse_article_page
from app.collectors.http import HttpClient
from app.collectors.registry import SOURCES_BY_SLUG
from app.core.logging import get_logger
from app.core.time import utcnow
from app.models import Article, ArticleAnalysis, ProcessingStatus, Source
from app.services.keywords import load_active_keywords, match_keywords, store_matches
from app.services.runs import RunRecorder

log = get_logger(__name__)

STALE_ERROR = "stale_processing_timeout"


async def recover_stale(session: AsyncSession, stale_minutes: int, max_attempts: int) -> int:
    cutoff = utcnow() - timedelta(minutes=stale_minutes)
    result = await session.execute(
        update(Article)
        .where(
            Article.processing_status == ProcessingStatus.PROCESSING,
            Article.processing_started_at < cutoff,
        )
        .values(
            processing_status=case(
                # Typed literals: Postgres needs the enum type, not plain text.
                (
                    Article.processing_attempts < max_attempts,
                    literal(ProcessingStatus.PENDING, Article.processing_status.type),
                ),
                else_=literal(ProcessingStatus.FAILED, Article.processing_status.type),
            ),
            processing_error=STALE_ERROR,
            processing_started_at=None,
        )
        .returning(Article.id)
    )
    recovered = len(result.all())
    await session.commit()
    if recovered:
        log.warning("processing.recovered_stale", count=recovered)
    return recovered


async def claim_batch(
    session: AsyncSession,
    limit: int,
    max_attempts: int,
    ids: Sequence[int] | None = None,
    exclude: Sequence[int] = (),
) -> list[int]:
    """Atomically move up to `limit` eligible articles to 'processing'.
    `exclude`: articles already tried in this run (a failure is retried next run)."""
    eligible = or_(
        Article.processing_status == ProcessingStatus.PENDING,
        and_(
            Article.processing_status == ProcessingStatus.FAILED,
            Article.processing_attempts < max_attempts,
        ),
    )
    subq = select(Article.id).where(eligible)
    if ids is not None:
        subq = subq.where(Article.id.in_(list(ids)))
    if exclude:
        subq = subq.where(Article.id.not_in(list(exclude)))
    subq = (
        subq.order_by(Article.published_at.desc())
        .limit(limit)
        .with_for_update(skip_locked=True)
        .scalar_subquery()
    )
    result = await session.execute(
        update(Article)
        .where(Article.id.in_(subq))
        .values(
            processing_status=ProcessingStatus.PROCESSING,
            processing_started_at=utcnow(),
            processing_attempts=Article.processing_attempts + 1,
        )
        .returning(Article.id)
        .execution_options(synchronize_session=False)
    )
    claimed = [row[0] for row in result.all()]
    await session.commit()
    return claimed


async def save_result(session: AsyncSession, article: Article, result: AnalysisResult) -> None:
    values = result.model_dump()
    stmt = insert(ArticleAnalysis).values(article_id=article.id, **values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[ArticleAnalysis.article_id, ArticleAnalysis.model_version],
        set_={k: stmt.excluded[k] for k in values if k != "model_version"},
    )
    await session.execute(stmt)
    article.processing_status = ProcessingStatus.COMPLETED
    article.processing_error = None
    article.processing_started_at = None


async def mark_failed(session: AsyncSession, article: Article, error: str) -> None:
    article.processing_status = ProcessingStatus.FAILED
    article.processing_error = error[:1000]
    article.processing_started_at = None


CLAIM_CHUNK = 4  # small claims: a run that hits its time budget leaves the rest pending


async def process_articles(
    sessionmaker: async_sessionmaker[AsyncSession],
    analyzer: ArticleAnalyzer,
    run: RunRecorder,
    *,
    batch_size: int,
    max_attempts: int,
    stale_minutes: int,
    leads: dict[int, str] | None = None,
    http: HttpClient | None = None,
    lead_chars: int = 1500,
    time_budget_seconds: float | None = None,
) -> None:
    """Analyse pending articles. `leads` carries in-memory page text from the collect
    step; for other articles (retries, backlog) the page is re-fetched via `http`.

    Articles are claimed a few at a time. Once `time_budget_seconds` is spent no new
    claims are made, so unprocessed articles stay `pending` (no attempt used) and the
    next scheduled run picks them up, instead of the CI job hitting its timeout."""
    leads = leads or {}
    deadline = time.monotonic() + time_budget_seconds if time_budget_seconds else None
    async with sessionmaker() as session:
        await recover_stale(session, stale_minutes, max_attempts)
        keywords = await load_active_keywords(session)

    remaining_leads = list(leads)
    tried: set[int] = set()
    done = 0
    while done < batch_size:
        if deadline is not None and time.monotonic() >= deadline:
            log.info("processing.time_budget_reached", processed=done)
            run.details.setdefault("processing", {})["time_budget_reached"] = True
            break
        want = min(CLAIM_CHUNK, batch_size - done)
        async with sessionmaker() as session:
            claimed: list[int] = []
            if remaining_leads:  # fresh articles from this run first, then the backlog
                claimed = await claim_batch(session, want, max_attempts, ids=remaining_leads)
                remaining_leads = [i for i in remaining_leads if i not in claimed]
                if not claimed:
                    remaining_leads = []
            if len(claimed) < want:
                claimed += await claim_batch(
                    session, want - len(claimed), max_attempts, exclude=[*tried, *claimed]
                )
        if not claimed:
            break
        for article_id in claimed:
            await _process_one(
                sessionmaker, analyzer, run, article_id, keywords, leads, http, lead_chars
            )
        tried.update(claimed)
        done += len(claimed)
    log.info("processing.done", processed=done)


async def _process_one(
    sessionmaker: async_sessionmaker[AsyncSession],
    analyzer: ArticleAnalyzer,
    run: RunRecorder,
    article_id: int,
    keywords,
    leads: dict[int, str],
    http: HttpClient | None,
    lead_chars: int,
) -> None:
    async with sessionmaker() as session:
        row = (
            await session.execute(
                select(Article, Source.display_excerpt, Source.slug)
                .join(Source)
                .where(Article.id == article_id)
            )
        ).one()
        article, display_excerpt, source_slug = row
        lead = leads.get(article_id)
        spec = SOURCES_BY_SLUG.get(source_slug)
        if lead is None and http is not None and spec and spec.collector.fetch_pages:
            lead = await _refetch_lead(http, article.url, lead_chars)
        try:
            result = await analyzer.analyze(
                ArticleInput(
                    title=article.title,
                    excerpt=article.excerpt,
                    lead_text=lead,
                    language=article.language,
                    display_excerpt=display_excerpt,
                )
            )
            await save_result(session, article, result)
            body = " ".join(
                filter(None, [article.excerpt, result.summary, " ".join(result.keywords)])
            )
            await store_matches(session, article.id, match_keywords(keywords, article.title, body))
            await session.commit()
            run.add(analyses_completed=1)
        except Exception as exc:  # AnalysisError or unexpected: record, keep going
            await session.rollback()
            message = str(exc) if isinstance(exc, AnalysisError) else f"{type(exc).__name__}: {exc}"
            await mark_failed(session, await session.get(Article, article_id), message)
            await session.commit()
            run.add(analyses_failed=1)
            run.error("analyze", exc, url=article.url)


async def _refetch_lead(http: HttpClient, url: str, lead_chars: int) -> str | None:
    try:
        return parse_article_page(await http.get_text(url), lead_chars).lead_text
    except Exception as exc:
        log.info("processing.refetch_failed", url=url, error=str(exc)[:200])
        return None
