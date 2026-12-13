"""Read queries for Story Intelligence (public API, read-only role)."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import Select, and_, desc, func, literal, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import TBILISI, tbilisi_today, utcnow
from app.models import Article, Source, Story, StoryAnalysis, StoryArticle
from app.repositories.analytics import local_day
from app.schemas.api import (
    DailyCount,
    SourceRef,
    StoryAIPreview,
    StoryAnalysisOut,
    StoryCitation,
    StoryListItem,
    StoryPublisher,
    StoryTimeline,
    StoryTimelineEntry,
)
from app.services.story_rules import story_status, trend_score

MIN_ARTICLES = 2  # single-article "stories" are internal seeds, never listed
ACTIVITY_DAYS = 7
_PUBLISHER = func.coalesce(Source.publisher, Source.slug)
_PUBLISHER_NAME = func.coalesce(Source.publisher_name, Source.name)


@dataclass
class StoryFilters:
    q: str | None = None  # safe tsquery from query_parser
    raw_q: str | None = None
    category: str | None = None
    status: str | None = None
    multi_source: bool = True
    date_from: datetime | None = None
    date_to: datetime | None = None


def _recent_activity():
    """Articles and distinct publishers per story in the last 24 hours."""
    since = utcnow() - timedelta(hours=24)
    return (
        select(
            StoryArticle.story_id,
            func.count().label("a24"),
            func.count(func.distinct(_PUBLISHER)).label("p24"),
        )
        .join(Article, Article.id == StoryArticle.article_id)
        .join(Source, Source.id == Article.source_id)
        .where(Article.published_at >= since)
        .group_by(StoryArticle.story_id)
        .subquery("recent")
    )


def _filtered(f: StoryFilters) -> tuple[Select, object]:
    recent = _recent_activity()
    stmt = (
        select(Story, func.coalesce(recent.c.a24, 0), func.coalesce(recent.c.p24, 0))
        .outerjoin(recent, recent.c.story_id == Story.id)
        .where(Story.article_count >= MIN_ARTICLES)
    )
    now = utcnow()
    conds = []
    if f.multi_source:
        conds.append(Story.source_count >= 2)
    if f.category:
        conds.append(Story.category == f.category)
    if f.status == "developing":
        conds.append(Story.last_published_at >= now - timedelta(hours=12))
    elif f.status == "stable":
        conds.append(
            and_(
                Story.last_published_at < now - timedelta(hours=12),
                Story.last_published_at >= now - timedelta(hours=72),
            )
        )
    elif f.status == "ended":
        conds.append(Story.last_published_at < now - timedelta(hours=72))
    if f.date_from:
        conds.append(Story.last_published_at >= f.date_from)
    if f.date_to:
        conds.append(Story.first_published_at < f.date_to)
    if f.q:
        tsq = func.to_tsquery("simple", f.q)
        member_match = (
            select(StoryArticle.article_id)
            .join(Article, Article.id == StoryArticle.article_id)
            .where(
                StoryArticle.story_id == Story.id,
                or_(
                    Article.search_vector.op("@@")(tsq),
                    func.similarity(Article.title, f.raw_q or "") > 0.3,
                ),
            )
            .exists()
        )
        conds.append(member_match)
    if conds:
        stmt = stmt.where(and_(*conds))
    trend = func.coalesce(recent.c.a24, 0) * (
        1 + 0.5 * func.greatest(func.coalesce(recent.c.p24, 0) - 1, 0)
    )
    return stmt, trend


async def list_stories(
    session: AsyncSession, f: StoryFilters, sort: str, page: int, page_size: int
) -> tuple[list[StoryListItem], int]:
    stmt, trend = _filtered(f)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if sort == "coverage":
        order = (desc(Story.source_count), desc(Story.article_count), desc(Story.last_published_at))
    elif sort == "trending":
        order = (desc(trend), desc(Story.source_count), desc(Story.last_published_at))
    else:
        order = (desc(Story.last_published_at), desc(Story.id))
    rows = (
        await session.execute(stmt.order_by(*order).limit(page_size).offset((page - 1) * page_size))
    ).all()
    return await _to_items(session, rows), total


async def trending_stories(session: AsyncSession, limit: int = 5) -> list[StoryListItem]:
    """Stories with coverage in the last 24 h, ranked by volume and publisher count."""
    stmt, trend = _filtered(StoryFilters(multi_source=False))
    rows = (
        await session.execute(
            stmt.where(trend > 0)
            .order_by(desc(trend), desc(Story.source_count), desc(Story.last_published_at))
            .limit(limit)
        )
    ).all()
    return await _to_items(session, rows)


async def get_story(session: AsyncSession, story_id: int) -> StoryListItem | None:
    stmt, _ = _filtered(StoryFilters(multi_source=False))
    row = (await session.execute(stmt.where(Story.id == story_id))).first()
    if row is None:
        return None
    return (await _to_items(session, [row]))[0]


async def _to_items(session: AsyncSession, rows) -> list[StoryListItem]:
    if not rows:
        return []
    ids = [r[0].id for r in rows]
    publishers = await _publishers(session, ids)
    activity = await _activity(session, ids)
    previews = await _previews(session, ids)
    headlines = await _headlines(session, [r[0].representative_article_id for r in rows])
    now = utcnow()
    items = []
    for story, a24, p24 in rows:
        items.append(
            StoryListItem(
                id=story.id,
                headline=headlines.get(story.representative_article_id, ""),
                representative_article_id=story.representative_article_id,
                category=story.category,
                status=story_status(story.last_published_at, now),
                article_count=story.article_count,
                source_count=story.source_count,
                publishers=publishers.get(story.id, []),
                first_published_at=story.first_published_at,
                last_published_at=story.last_published_at,
                articles_24h=a24,
                trend_score=trend_score(a24, p24),
                activity=activity.get(story.id, []),
                ai=previews.get(story.id),
            )
        )
    return items


async def _publishers(session: AsyncSession, ids: list[int]) -> dict[int, list[StoryPublisher]]:
    rows = await session.execute(
        select(StoryArticle.story_id, _PUBLISHER, func.min(_PUBLISHER_NAME), func.count())
        .join(Article, Article.id == StoryArticle.article_id)
        .join(Source, Source.id == Article.source_id)
        .where(StoryArticle.story_id.in_(ids))
        .group_by(StoryArticle.story_id, _PUBLISHER)
        .order_by(StoryArticle.story_id, desc(func.count()), _PUBLISHER)
    )
    out: dict[int, list[StoryPublisher]] = defaultdict(list)
    for story_id, publisher, name, count in rows:
        out[story_id].append(StoryPublisher(publisher=publisher, name=name, article_count=count))
    return out


async def _activity(session: AsyncSession, ids: list[int]) -> dict[int, list[DailyCount]]:
    """Articles per Tbilisi day over the last week, zero-filled (for sparklines)."""
    today = tbilisi_today()
    days = [today - timedelta(days=n) for n in range(ACTIVITY_DAYS - 1, -1, -1)]
    start = datetime.combine(days[0], datetime.min.time(), TBILISI)
    day = local_day(Article.published_at)  # one expression object: one bound parameter
    rows = await session.execute(
        select(StoryArticle.story_id, day, func.count())
        .join(Article, Article.id == StoryArticle.article_id)
        .where(StoryArticle.story_id.in_(ids), Article.published_at >= start)
        .group_by(StoryArticle.story_id, day)
    )
    counts: dict[int, dict[date, int]] = defaultdict(dict)
    for story_id, day, count in rows:
        counts[story_id][day] = count
    return {
        sid: [DailyCount(day=d, count=counts.get(sid, {}).get(d, 0)) for d in days] for sid in ids
    }


async def _latest_analysis(session: AsyncSession, ids: list[int]) -> dict[int, StoryAnalysis]:
    rows = (
        await session.execute(
            select(StoryAnalysis)
            .where(StoryAnalysis.story_id.in_(ids), StoryAnalysis.status == "completed")
            .order_by(StoryAnalysis.story_id, desc(StoryAnalysis.generated_at))
            .ext(distinct_on(StoryAnalysis.story_id))
        )
    ).scalars()
    return {a.story_id: a for a in rows}


async def _previews(session: AsyncSession, ids: list[int]) -> dict[int, StoryAIPreview]:
    out = {}
    for sid, a in (await _latest_analysis(session, ids)).items():
        out[sid] = StoryAIPreview(
            title={lang: c["title"] for lang, c in a.payload.items()},
            overview={lang: c["overview"] for lang, c in a.payload.items()},
            model_version=a.model_version,
            generated_at=a.generated_at,
        )
    return out


async def _headlines(session: AsyncSession, article_ids: list[int | None]) -> dict[int, str]:
    wanted = [i for i in article_ids if i]
    if not wanted:
        return {}
    rows = await session.execute(select(Article.id, Article.title).where(Article.id.in_(wanted)))
    return dict(rows.all())


async def story_timeline(session: AsyncSession, story_id: int) -> StoryTimeline | None:
    if not await session.scalar(select(literal(1)).where(Story.id == story_id)):
        return None
    rows = await session.execute(
        select(Article, Source, _PUBLISHER, _PUBLISHER_NAME, StoryArticle)
        .join(StoryArticle, StoryArticle.article_id == Article.id)
        .join(Source, Source.id == Article.source_id)
        .where(StoryArticle.story_id == story_id)
        .order_by(Article.published_at, Article.id)
    )
    entries: list[StoryTimelineEntry] = []
    per_day: dict[date, int] = defaultdict(int)
    pubs: dict[str, list] = {}
    for a, s, publisher, publisher_name, sa in rows:
        entries.append(
            StoryTimelineEntry(
                article_id=a.id,
                title=a.title,
                url=a.url,
                source=SourceRef(slug=s.slug, name=s.name),
                publisher=publisher,
                publisher_name=publisher_name,
                language=a.language,
                published_at=a.published_at,
                similarity=round(sa.similarity, 3),
                method=sa.method,
            )
        )
        per_day[a.published_at.astimezone(TBILISI).date()] += 1
        pubs.setdefault(publisher, [publisher_name, 0])[1] += 1
    days = sorted(per_day)
    filled = (
        [days[0] + timedelta(days=n) for n in range((days[-1] - days[0]).days + 1)] if days else []
    )
    return StoryTimeline(
        story_id=story_id,
        entries=entries,
        per_day=[DailyCount(day=d, count=per_day.get(d, 0)) for d in filled],
        publishers=sorted(
            (StoryPublisher(publisher=p, name=n, article_count=c) for p, (n, c) in pubs.items()),
            key=lambda x: (-x.article_count, x.name),
        ),
    )


async def story_analysis(session: AsyncSession, story_id: int) -> StoryAnalysisOut | None:
    story = await session.get(Story, story_id)
    if story is None:
        return None
    a = (await _latest_analysis(session, [story_id])).get(story_id)
    if a is None:
        return None
    ids = [s["article_id"] for s in a.sources]
    rows = await session.execute(
        select(Article, Source, _PUBLISHER_NAME)
        .join(Source, Source.id == Article.source_id)
        .where(Article.id.in_(ids))
    )
    by_id = {art.id: (art, src, name) for art, src, name in rows}
    citations = []
    for s in a.sources:
        hit = by_id.get(s["article_id"])
        if hit is None:  # article deleted since: its citation number simply has no link
            continue
        art, src, name = hit
        citations.append(
            StoryCitation(
                n=s["n"],
                article_id=art.id,
                title=art.title,
                url=art.url,
                source=SourceRef(slug=src.slug, name=src.name),
                publisher_name=name,
                published_at=art.published_at,
            )
        )
    dropped = sum(
        sum(c.get("dropped", {}).values()) for c in a.checks.values() if isinstance(c, dict)
    )
    return StoryAnalysisOut(
        story_id=story_id,
        model_version=a.model_version,
        generated_at=a.generated_at,
        analysed_article_count=a.article_count,
        current_article_count=story.article_count,
        languages=list(a.payload.keys()),
        content=a.payload,
        sources=citations,
        claims_dropped=dropped,
    )
