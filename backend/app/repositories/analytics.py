"""Aggregations for the dashboard, analytics, keyword and source pages.

Every number is computed from stored rows with SQL; nothing is estimated or mocked.
Day buckets use Tbilisi local time (UTC+4) so "today" matches what users expect.
"""

from datetime import date, datetime, timedelta

from sqlalchemy import Date, case, cast, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.time import tbilisi_day_bounds_utc, tbilisi_today, utcnow
from app.models import (
    Article,
    ArticleAnalysis,
    ArticleKeywordMatch,
    CollectionRun,
    MonitoringKeyword,
    ProcessingStatus,
    RunStatus,
    Source,
)
from app.repositories.articles import latest_analysis_subquery
from app.schemas.api import (
    DailyCount,
    KeywordOut,
    NameCount,
    RelatedKeyword,
    RunOut,
    SeriesPoint,
    SourceOut,
)


def local_day(col):
    """Timestamp -> calendar date in Asia/Tbilisi."""
    return cast(func.timezone("Asia/Tbilisi", col), Date)


def fill_days(rows: dict[date, int], days: int, end: date | None = None) -> list[DailyCount]:
    end = end or tbilisi_today()
    return [
        DailyCount(day=d, count=rows.get(d, 0))
        for d in (end - timedelta(days=i) for i in range(days - 1, -1, -1))
    ]


async def daily_volume(session: AsyncSession, days: int) -> list[DailyCount]:
    start, _ = tbilisi_day_bounds_utc(tbilisi_today() - timedelta(days=days - 1))
    day = local_day(Article.published_at)
    rows = await session.execute(
        select(day, func.count()).where(Article.published_at >= start).group_by(day)
    )
    return fill_days(dict(rows.all()), days)


async def counts_by(
    session: AsyncSession,
    column,
    since: datetime | None,
    limit: int = 20,
    join_analysis: bool = False,
) -> list[NameCount]:
    stmt = select(column, func.count()).select_from(Article)
    if join_analysis:
        la = latest_analysis_subquery()
        LA = aliased(ArticleAnalysis, la)
        column = getattr(LA, column.key)
        stmt = (
            select(column, func.count()).select_from(Article).join(LA, LA.article_id == Article.id)
        )
    else:
        stmt = stmt.join(Source)
    if since:
        stmt = stmt.where(Article.published_at >= since)
    stmt = (
        stmt.where(column.is_not(None)).group_by(column).order_by(desc(func.count())).limit(limit)
    )
    return [NameCount(name=str(n), count=c) for n, c in (await session.execute(stmt)).all()]


async def keyword_stats(
    session: AsyncSession, slug: str | None = None, limit: int | None = None
) -> list[KeywordOut]:
    now = utcnow()
    w1, w2 = now - timedelta(days=7), now - timedelta(days=14)
    in_7 = case((Article.published_at >= w1, ArticleKeywordMatch.mention_count), else_=0)
    in_prev = case(
        (Article.published_at.between(w2, w1), ArticleKeywordMatch.mention_count), else_=0
    )
    stmt = (
        select(
            MonitoringKeyword,
            func.coalesce(func.sum(ArticleKeywordMatch.mention_count), 0),
            func.count(ArticleKeywordMatch.article_id),
            func.coalesce(func.sum(in_7), 0),
            func.coalesce(func.sum(in_prev), 0),
        )
        .outerjoin(ArticleKeywordMatch, ArticleKeywordMatch.keyword_id == MonitoringKeyword.id)
        .outerjoin(Article, Article.id == ArticleKeywordMatch.article_id)
        .where(MonitoringKeyword.is_active.is_(True))
        .group_by(MonitoringKeyword.id)
        .order_by(desc(func.coalesce(func.sum(in_7), 0)), MonitoringKeyword.term)
    )
    if slug:
        stmt = stmt.where(MonitoringKeyword.slug == slug)
    if limit:
        stmt = stmt.limit(limit)
    out = []
    for kw, total, n_articles, m7, mprev in (await session.execute(stmt)).all():
        trend = round(100 * (m7 - mprev) / mprev, 1) if mprev else None
        out.append(
            KeywordOut(
                slug=kw.slug,
                term=kw.term,
                group=kw.group,
                aliases=kw.aliases or [],
                total_mentions=int(total),
                article_count=int(n_articles),
                mentions_7d=int(m7),
                mentions_prev_7d=int(mprev),
                trend_pct=trend,
            )
        )
    return out


async def keyword_history(session: AsyncSession, slug: str, days: int) -> list[DailyCount]:
    start, _ = tbilisi_day_bounds_utc(tbilisi_today() - timedelta(days=days - 1))
    day = local_day(Article.published_at)
    rows = await session.execute(
        select(day, func.sum(ArticleKeywordMatch.mention_count))
        .join(ArticleKeywordMatch, ArticleKeywordMatch.article_id == Article.id)
        .join(MonitoringKeyword)
        .where(MonitoringKeyword.slug == slug, Article.published_at >= start)
        .group_by(day)
    )
    return fill_days({d: int(c) for d, c in rows.all()}, days)


async def related_keywords(
    session: AsyncSession, slug: str, limit: int = 10
) -> list[RelatedKeyword]:
    """Co-occurring monitored keywords plus the most frequent AI-extracted keywords
    in the same articles."""
    kw_articles = (
        select(ArticleKeywordMatch.article_id)
        .join(MonitoringKeyword)
        .where(MonitoringKeyword.slug == slug)
        .subquery()
    )
    monitored = await session.execute(
        select(MonitoringKeyword.term, func.count())
        .join(ArticleKeywordMatch)
        .where(
            ArticleKeywordMatch.article_id.in_(select(kw_articles)),
            MonitoringKeyword.slug != slug,
        )
        .group_by(MonitoringKeyword.term)
        .order_by(desc(func.count()))
        .limit(limit)
    )
    la = latest_analysis_subquery()
    LA = aliased(ArticleAnalysis, la)
    kw = func.unnest(LA.keywords).label("kw")
    extracted_sub = select(kw).where(LA.article_id.in_(select(kw_articles))).subquery()
    extracted = await session.execute(
        select(extracted_sub.c.kw, func.count())
        .group_by(extracted_sub.c.kw)
        .order_by(desc(func.count()))
        .limit(limit)
    )
    out = [RelatedKeyword(term=t, count=c, kind="monitored") for t, c in monitored.all()]
    out += [
        RelatedKeyword(term=t, count=c, kind="ai_extracted") for t, c in extracted.all() if c > 1
    ]
    return out


async def watch_term_counts(
    session: AsyncSession, tsquery: str, days: int
) -> tuple[int, list[DailyCount]]:
    """Ad-hoc (personal watchlist) term: counted over titles, excerpts and AI summaries."""
    la = latest_analysis_subquery()
    LA = aliased(ArticleAnalysis, la)
    tsq = func.to_tsquery("simple", tsquery)
    start, _ = tbilisi_day_bounds_utc(tbilisi_today() - timedelta(days=days - 1))
    day = local_day(Article.published_at)
    cond = or_(Article.search_vector.op("@@")(tsq), LA.search_vector.op("@@")(tsq))
    rows = await session.execute(
        select(day, func.count())
        .select_from(Article)
        .outerjoin(LA, LA.article_id == Article.id)
        .where(cond, Article.published_at >= start)
        .group_by(day)
    )
    history = fill_days(dict(rows.all()), days)
    return sum(h.count for h in history), history


async def source_overview(session: AsyncSession) -> list[SourceOut]:
    week = utcnow() - timedelta(days=7)
    stats = (
        select(
            Article.source_id,
            func.count().label("n"),
            func.count().filter(Article.published_at >= week).label("n7"),
            func.max(Article.published_at).label("last_pub"),
            func.max(Article.collected_at).label("last_col"),
        )
        .group_by(Article.source_id)
        .subquery()
    )
    rows = (
        await session.execute(
            select(Source, stats.c.n, stats.c.n7, stats.c.last_pub, stats.c.last_col)
            .outerjoin(stats, stats.c.source_id == Source.id)
            .order_by(Source.name)
        )
    ).all()
    # Status of each source in the most recent collecting run.
    last_run = (
        await session.execute(
            select(CollectionRun)
            .where(
                CollectionRun.job_type.in_(["pipeline", "collect"]),
                CollectionRun.status != RunStatus.RUNNING,
            )
            .order_by(desc(CollectionRun.started_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    details = (last_run.details or {}) if last_run else {}
    out = []
    for src, n, n7, last_pub, last_col in rows:
        run_status = (details.get(src.slug) or {}).get("status")
        if not src.enabled:
            status = "disabled"
        elif run_status is None:
            status = "pending"
        else:
            status = {"ok": "operational", "partial": "degraded"}.get(run_status, "failing")
        out.append(
            SourceOut(
                slug=src.slug,
                name=src.name,
                homepage_url=src.homepage_url,
                feed_url=src.feed_url,
                method=src.method,
                language=src.language,
                enabled=src.enabled,
                display_excerpt=src.display_excerpt,
                terms_url=src.terms_url,
                terms_note=src.terms_note,
                article_count=n or 0,
                articles_last_7d=n7 or 0,
                last_article_at=last_pub,
                last_collected_at=last_col,
                last_run_status=run_status,
                status=status,
            )
        )
    return out


async def success_rate(session: AsyncSession, days: int = 7) -> float | None:
    since = utcnow() - timedelta(days=days)
    rows = (
        await session.execute(
            select(CollectionRun.status, func.count())
            .where(
                CollectionRun.started_at >= since,
                CollectionRun.job_type.in_(["pipeline", "collect"]),
                CollectionRun.status != RunStatus.RUNNING,
            )
            .group_by(CollectionRun.status)
        )
    ).all()
    total = sum(c for _, c in rows)
    if not total:
        return None
    ok = sum(c for s, c in rows if s == RunStatus.SUCCESS) + 0.5 * sum(
        c for s, c in rows if s == RunStatus.PARTIAL
    )
    return round(100 * ok / total, 1)


async def latest_run(session: AsyncSession) -> RunOut | None:
    run = (
        await session.execute(
            select(CollectionRun).order_by(desc(CollectionRun.started_at)).limit(1)
        )
    ).scalar_one_or_none()
    return RunOut.model_validate(run) if run else None


async def series_by_source(session: AsyncSession, days: int) -> list[SeriesPoint]:
    start, _ = tbilisi_day_bounds_utc(tbilisi_today() - timedelta(days=days - 1))
    day = local_day(Article.published_at)
    rows = await session.execute(
        select(day, Source.name, func.count())
        .join(Source)
        .where(Article.published_at >= start)
        .group_by(day, Source.name)
    )
    return _pivot(rows.all(), days)


async def keyword_series(session: AsyncSession, days: int, top: int = 5) -> list[SeriesPoint]:
    top_kw = [k.term for k in await keyword_stats(session, limit=top) if k.total_mentions]
    if not top_kw:
        return []
    start, _ = tbilisi_day_bounds_utc(tbilisi_today() - timedelta(days=days - 1))
    day = local_day(Article.published_at)
    rows = await session.execute(
        select(day, MonitoringKeyword.term, func.sum(ArticleKeywordMatch.mention_count))
        .join(ArticleKeywordMatch, ArticleKeywordMatch.article_id == Article.id)
        .join(MonitoringKeyword)
        .where(Article.published_at >= start, MonitoringKeyword.term.in_(top_kw))
        .group_by(day, MonitoringKeyword.term)
    )
    return _pivot(rows.all(), days, keys=top_kw)


def _pivot(rows, days: int, keys: list[str] | None = None) -> list[SeriesPoint]:
    data: dict[date, dict[str, int]] = {}
    names = set(keys or [])
    for d, name, c in rows:
        data.setdefault(d, {})[name] = int(c)
        names.add(name)
    return [
        SeriesPoint(day=p.day, values={n: data.get(p.day, {}).get(n, 0) for n in sorted(names)})
        for p in fill_days({}, days)
    ]


async def sentiment_by_category(session: AsyncSession, since: datetime) -> list[dict]:
    la = latest_analysis_subquery()
    LA = aliased(ArticleAnalysis, la)
    rows = await session.execute(
        select(LA.category, LA.sentiment, func.count())
        .join(Article, Article.id == LA.article_id)
        .where(Article.published_at >= since, LA.sentiment.is_not(None))
        .group_by(LA.category, LA.sentiment)
    )
    data: dict[str, dict] = {}
    for cat, sent, c in rows.all():
        data.setdefault(cat, {"category": cat, "positive": 0, "neutral": 0, "negative": 0})[
            sent
        ] = c
    return sorted(data.values(), key=lambda r: -(r["positive"] + r["neutral"] + r["negative"]))


async def top_ai_keywords(
    session: AsyncSession, since: datetime, limit: int = 15
) -> list[NameCount]:
    la = latest_analysis_subquery()
    LA = aliased(ArticleAnalysis, la)
    sub = (
        select(func.unnest(LA.keywords).label("kw"))
        .join(Article, Article.id == LA.article_id)
        .where(Article.published_at >= since)
        .subquery()
    )
    rows = await session.execute(
        select(sub.c.kw, func.count()).group_by(sub.c.kw).order_by(desc(func.count())).limit(limit)
    )
    return [NameCount(name=k, count=c) for k, c in rows.all()]


async def processing_breakdown(session: AsyncSession) -> list[NameCount]:
    rows = await session.execute(
        select(Article.processing_status, func.count()).group_by(Article.processing_status)
    )
    return [
        NameCount(name=s.value if isinstance(s, ProcessingStatus) else str(s), count=c)
        for s, c in rows.all()
    ]
