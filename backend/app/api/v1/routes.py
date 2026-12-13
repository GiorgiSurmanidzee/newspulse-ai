"""Versioned public REST API (read-only role) plus token-protected admin triggers."""

import asyncio
import math
from datetime import date, datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.schemas import CATEGORIES
from app.core.config import get_settings
from app.core.database import get_read_session
from app.core.security import limiter, require_admin
from app.core.time import tbilisi_day_bounds_utc, tbilisi_today, utcnow
from app.models import (
    Article,
    ArticleAnalysis,
    CollectionRun,
    DailyReport,
    MonitoringKeyword,
    PreparedAnswer,
    Source,
)
from app.repositories import analytics as an
from app.repositories import stories as st
from app.repositories.articles import ArticleFilters, get_article, list_articles
from app.schemas.api import (
    AISearchRequest,
    AISearchResponse,
    AnalyticsOut,
    ArticleDetail,
    ArticleOut,
    BriefingOut,
    DashboardOut,
    ErrorResponse,
    KeywordDetail,
    KeywordOut,
    Page,
    ReportListItem,
    ReportOut,
    RunDetail,
    RunErrorOut,
    RunOut,
    SourceOut,
    StoryAnalysisOut,
    StoryListItem,
    StoryTimeline,
    WatchTermOut,
)
from app.services.ai_search import answer_question
from app.services.query_parser import parse_query

router = APIRouter(
    prefix="/api/v1",
    responses={
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        500: {"model": ErrorResponse},
    },
)
Session = Annotated[AsyncSession, Depends(get_read_session)]
PageNum = Annotated[int, Query(ge=1, le=10_000, description="1-based page number")]
PageSize = Annotated[int, Query(ge=1, le=100)]
Category = Literal[CATEGORIES]  # type: ignore[valid-type]


def page_of(items, total: int, page: int, size: int) -> dict:
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": size,
        "pages": max(1, math.ceil(total / size)),
    }


def _day_start(d: date | None) -> datetime | None:
    return tbilisi_day_bounds_utc(d)[0] if d else None


def _day_end(d: date | None) -> datetime | None:
    return tbilisi_day_bounds_utc(d)[1] if d else None


# ---------------------------------------------------------------- dashboard
@router.get("/dashboard", response_model=DashboardOut, tags=["analytics"])
async def dashboard(session: Session) -> DashboardOut:
    today_start, _ = tbilisi_day_bounds_utc(tbilisi_today())
    week = utcnow() - timedelta(days=7)
    total = await session.scalar(select(func.count()).select_from(Article)) or 0
    today = (
        await session.scalar(
            select(func.count()).select_from(Article).where(Article.published_at >= today_start)
        )
        or 0
    )
    analyzed = (
        await session.scalar(select(func.count(func.distinct(ArticleAnalysis.article_id)))) or 0
    )
    sources = await an.source_overview(session)
    recent, _ = await list_articles(session, ArticleFilters(), "newest", 1, 8)
    return DashboardOut(
        total_articles=total,
        articles_today=today,
        active_sources=sum(
            1 for s in sources if s.enabled and s.status in ("operational", "degraded")
        ),
        total_sources=len(sources),
        monitored_keywords=await session.scalar(
            select(func.count()).select_from(MonitoringKeyword).where(MonitoringKeyword.is_active)
        )
        or 0,
        analyzed_articles=analyzed,
        collection_success_rate=await an.success_rate(session),
        coverage=await an.daily_volume(session, 14),
        top_sources=await an.counts_by(session, Source.name, week, limit=6),
        trending_keywords=[k for k in await an.keyword_stats(session, limit=8) if k.mentions_7d],
        sentiment=await an.counts_by(session, ArticleAnalysis.sentiment, week, join_analysis=True),
        categories=await an.counts_by(session, ArticleAnalysis.category, week, join_analysis=True),
        recent_articles=recent,
        latest_run=await an.latest_run(session),
        trending_stories=await st.trending_stories(session, limit=5),
    )


# ---------------------------------------------------------------- stories
StoryId = Annotated[int, Path(ge=1, le=2**31 - 1)]


@router.get("/stories", response_model=Page[StoryListItem], tags=["stories"])
async def stories(
    session: Session,
    page: PageNum = 1,
    page_size: PageSize = 20,
    q: Annotated[str | None, Query(max_length=200, description="Search member headlines")] = None,
    category: Category | None = None,
    status: Literal["developing", "stable", "ended"] | None = None,
    multi_source: Annotated[
        bool, Query(description="Only stories covered by two or more publishers")
    ] = True,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: Literal["latest", "coverage", "trending"] = "latest",
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from must be before date_to")
    parsed = parse_query(q) if q else None
    if q and not (parsed and parsed.tsquery):
        return page_of([], 0, page, page_size)
    filters = st.StoryFilters(
        q=parsed.tsquery if parsed else None,
        raw_q=" ".join(parsed.terms) if parsed else None,
        category=category,
        status=status,
        multi_source=multi_source,
        date_from=_day_start(date_from),
        date_to=_day_end(date_to),
    )
    items, total = await st.list_stories(session, filters, sort, page, page_size)
    return page_of(items, total, page, page_size)


@router.get("/stories/{story_id}", response_model=StoryListItem, tags=["stories"])
async def story_detail(story_id: StoryId, session: Session):
    story = await st.get_story(session, story_id)
    if story is None or story.article_count < st.MIN_ARTICLES:
        raise HTTPException(404, "Story not found")
    return story


@router.get("/stories/{story_id}/articles", response_model=list[ArticleOut], tags=["stories"])
async def story_articles(story_id: StoryId, session: Session):
    story = await st.get_story(session, story_id)
    if story is None or story.article_count < st.MIN_ARTICLES:
        raise HTTPException(404, "Story not found")
    items, _ = await list_articles(session, ArticleFilters(story_id=story_id), "newest", 1, 100)
    return items


@router.get("/stories/{story_id}/timeline", response_model=StoryTimeline, tags=["stories"])
async def story_timeline(story_id: StoryId, session: Session):
    timeline = await st.story_timeline(session, story_id)
    if timeline is None or len(timeline.entries) < st.MIN_ARTICLES:
        raise HTTPException(404, "Story not found")
    return timeline


@router.get("/stories/{story_id}/analysis", response_model=StoryAnalysisOut, tags=["stories"])
async def story_analysis(story_id: StoryId, session: Session):
    analysis = await st.story_analysis(session, story_id)
    if analysis is None:
        raise HTTPException(404, "No AI analysis for this story yet")
    return analysis


# ---------------------------------------------------------------- articles
@router.get("/articles", response_model=Page[ArticleOut], tags=["articles"])
async def articles(
    session: Session,
    page: PageNum = 1,
    page_size: PageSize = 20,
    q: Annotated[str | None, Query(max_length=200, description="Full-text search")] = None,
    source: Annotated[list[str] | None, Query(max_length=10)] = None,
    category: Category | None = None,
    sentiment: Literal["positive", "neutral", "negative"] | None = None,
    language: Literal["ka", "en"] | None = None,
    keyword: Annotated[
        str | None, Query(max_length=128, description="Monitored keyword slug")
    ] = None,
    date_from: date | None = None,
    date_to: date | None = None,
    sort: Literal["newest", "oldest", "relevance"] = "newest",
):
    if date_from and date_to and date_from > date_to:
        raise HTTPException(422, "date_from must be before date_to")
    parsed = parse_query(q) if q else None
    filters = ArticleFilters(
        q=parsed.tsquery if parsed else None,
        raw_q=" ".join(parsed.terms) if parsed else None,
        source=source,
        category=category,
        sentiment=sentiment,
        language=language,
        keyword=keyword,
        date_from=_day_start(date_from),
        date_to=_day_end(date_to),
    )
    if q and not filters.q:
        return page_of([], 0, page, page_size)
    items, total = await list_articles(session, filters, sort, page, page_size)
    return page_of(items, total, page, page_size)


@router.get("/articles/{article_id}", response_model=ArticleDetail, tags=["articles"])
async def article_detail(article_id: Annotated[int, Path(ge=1, le=2**31 - 1)], session: Session):
    detail = await get_article(session, article_id)
    if not detail:
        raise HTTPException(404, "Article not found")
    return detail


@router.get("/search", response_model=Page[ArticleOut], tags=["search"])
async def search(
    session: Session,
    q: Annotated[str, Query(min_length=2, max_length=200)],
    page: PageNum = 1,
    page_size: PageSize = 20,
    source: Annotated[list[str] | None, Query(max_length=10)] = None,
    category: Category | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
):
    """Keyword search (Georgian-aware prefix matching + trigram similarity), ranked."""
    parsed = parse_query(q)
    if not parsed.tsquery:
        return page_of([], 0, page, page_size)
    filters = ArticleFilters(
        q=parsed.tsquery,
        raw_q=" ".join(parsed.terms),
        source=source,
        category=category,
        date_from=_day_start(date_from) or parsed.date_from,
        date_to=_day_end(date_to),
    )
    items, total = await list_articles(session, filters, "relevance", page, page_size)
    return page_of(items, total, page, page_size)


# ---------------------------------------------------------------- AI search
@router.post("/ai/search", response_model=AISearchResponse, tags=["search"])
@limiter.limit(lambda: get_settings().rate_limit_ai_search)
async def ai_search(request: Request, body: AISearchRequest, session: Session):
    """Question answering over collected news. Returns a generated, cited answer only
    when an LLM provider is configured; otherwise ranked articles (mode=extractive)."""
    llm = request.app.state.llm
    try:
        return await asyncio.wait_for(answer_question(session, body.question, body.days, llm), 60)
    except TimeoutError as exc:
        raise HTTPException(503, "Search timed out, please retry") from exc


@router.get("/ai/briefings", response_model=list[BriefingOut], tags=["search"])
async def briefings(session: Session):
    """Pre-generated, source-grounded briefings (created daily by the local LLM in CI)."""
    rows = (
        await session.scalars(select(PreparedAnswer).order_by(PreparedAnswer.question_key))
    ).all()
    return [BriefingOut.model_validate(r, from_attributes=True) for r in rows]


# ---------------------------------------------------------------- sources & keywords
@router.get("/sources", response_model=list[SourceOut], tags=["sources"])
async def sources(session: Session):
    return await an.source_overview(session)


@router.get("/keywords", response_model=list[KeywordOut], tags=["keywords"])
async def keywords(session: Session):
    return await an.keyword_stats(session)


@router.get("/keywords/watch", response_model=list[WatchTermOut], tags=["keywords"])
async def watch_terms(
    session: Session,
    terms: Annotated[
        list[str], Query(min_length=1, max_length=5, description="Up to 5 personal terms")
    ],
    days: Annotated[int, Query(ge=7, le=90)] = 30,
):
    """Personal watchlist: terms are stored in the visitor's browser, never on the server."""
    out = []
    for raw in terms:
        term = raw.strip()[:60]
        parsed = parse_query(term)
        if not parsed.tsquery:
            continue
        total, history = await an.watch_term_counts(session, parsed.tsquery, days)
        latest, _ = await list_articles(
            session, ArticleFilters(q=parsed.tsquery, raw_q=term), "newest", 1, 5
        )
        out.append(WatchTermOut(term=term, article_count=total, history=history, latest=latest))
    return out


@router.get("/keywords/{slug}", response_model=KeywordDetail, tags=["keywords"])
async def keyword_detail(
    slug: str, session: Session, days: Annotated[int, Query(ge=7, le=90)] = 30
):
    stats = await an.keyword_stats(session, slug=slug)
    if not stats:
        raise HTTPException(404, "Keyword not found")
    recent, _ = await list_articles(session, ArticleFilters(keyword=slug), "newest", 1, 10)
    return KeywordDetail(
        **stats[0].model_dump(),
        history=await an.keyword_history(session, slug, days),
        related=await an.related_keywords(session, slug),
        articles=recent,
    )


# ---------------------------------------------------------------- analytics
@router.get("/analytics", response_model=AnalyticsOut, tags=["analytics"])
async def analytics(session: Session, days: Annotated[int, Query(ge=7, le=90)] = 30):
    since = tbilisi_day_bounds_utc(tbilisi_today() - timedelta(days=days - 1))[0]
    volume = await an.daily_volume(session, days)
    return AnalyticsOut(
        days=days,
        total_articles=sum(v.count for v in volume),
        volume=volume,
        volume_by_source=await an.series_by_source(session, days),
        sources=await an.counts_by(session, Source.name, since),
        categories=await an.counts_by(session, ArticleAnalysis.category, since, join_analysis=True),
        languages=await an.counts_by(session, Article.language, since),
        sentiment=await an.counts_by(session, ArticleAnalysis.sentiment, since, join_analysis=True),
        sentiment_by_category=await an.sentiment_by_category(session, since),
        keyword_trends=await an.keyword_series(session, days),
        top_keywords=[
            {"name": k.term, "count": k.total_mentions}
            for k in await an.keyword_stats(session)
            if k.total_mentions
        ][:10],
        top_ai_keywords=await an.top_ai_keywords(session, since),
        processing=await an.processing_breakdown(session),
    )


# ---------------------------------------------------------------- reports
@router.get("/reports", response_model=Page[ReportListItem], tags=["reports"])
async def reports(session: Session, page: PageNum = 1, page_size: PageSize = 20):
    total = await session.scalar(select(func.count()).select_from(DailyReport)) or 0
    rows = (
        await session.scalars(
            select(DailyReport)
            .order_by(desc(DailyReport.report_date))
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).all()
    items = [
        ReportListItem(
            id=r.id,
            report_date=r.report_date,
            generated_at=r.generated_at,
            article_count=r.article_count,
            summary_method=r.summary_method,
            headline=(r.payload.get("developments") or [{}])[0].get("title"),
        )
        for r in rows
    ]
    return page_of(items, total, page, page_size)


@router.get("/reports/{report_id}", response_model=ReportOut, tags=["reports"])
async def report_detail(report_id: Annotated[int, Path(ge=1, le=2**31 - 1)], session: Session):
    report = await session.get(DailyReport, report_id)
    if not report:
        raise HTTPException(404, "Report not found")
    return ReportOut.model_validate(report, from_attributes=True)


# ---------------------------------------------------------------- automation logs
# Sortable columns of the Automation Logs table: an allowlist, never a raw column name.
RunSort = Literal[
    "started_at",
    "status",
    "duration_ms",
    "articles_inserted",
    "duplicates_skipped",
    "analyses_completed",
    "error_count",
]
RUN_SORT_COLUMNS = {
    "started_at": CollectionRun.started_at,
    "status": CollectionRun.status,
    "duration_ms": CollectionRun.duration_ms,
    "articles_inserted": CollectionRun.articles_inserted,
    "duplicates_skipped": CollectionRun.duplicates_skipped,
    "analyses_completed": CollectionRun.analyses_completed,
    "error_count": CollectionRun.error_count,
}


@router.get("/collection-runs", response_model=Page[RunOut], tags=["automation"])
async def collection_runs(
    session: Session,
    page: PageNum = 1,
    page_size: PageSize = 20,
    job_type: Literal["pipeline", "collect", "process", "report"] | None = None,
    sort: RunSort = "started_at",
    order: Literal["asc", "desc"] = "desc",
):
    stmt = select(CollectionRun)
    if job_type:
        stmt = stmt.where(CollectionRun.job_type == job_type)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    column = RUN_SORT_COLUMNS[sort]
    key = column.asc() if order == "asc" else column.desc()
    rows = (
        await session.scalars(
            # nulls (runs still going) last either way; id breaks ties so pages are stable
            stmt.order_by(key.nulls_last(), CollectionRun.id.desc())
            .limit(page_size)
            .offset((page - 1) * page_size)
        )
    ).all()
    return page_of([RunOut.model_validate(r) for r in rows], total, page, page_size)


@router.get("/collection-runs/{run_id}", response_model=RunDetail, tags=["automation"])
async def collection_run_detail(run_id: Annotated[int, Path(ge=1, le=2**31 - 1)], session: Session):
    run = await session.get(CollectionRun, run_id)
    if not run:
        raise HTTPException(404, "Run not found")
    from app.models import CollectionError

    errors = (
        await session.scalars(
            select(CollectionError)
            .where(CollectionError.run_id == run_id)
            .order_by(CollectionError.id)
            .limit(200)
        )
    ).all()
    return RunDetail(
        **RunOut.model_validate(run).model_dump(),
        errors=[RunErrorOut.model_validate(e) for e in errors],
    )


# ---------------------------------------------------------------- admin (protected)
admin = APIRouter(
    prefix="/api/v1/admin",
    tags=["admin"],
    dependencies=[Depends(require_admin)],
    include_in_schema=True,
)


@admin.post("/jobs/collect", status_code=202)
@limiter.limit("2/hour")
async def trigger_collect(request: Request, background: BackgroundTasks):
    """Start a collection run (no AI) in the background. Requires X-Admin-Token."""
    from app.services.admin_jobs import run_collect_job

    background.add_task(run_collect_job)
    return {"status": "accepted", "job": "collect"}
