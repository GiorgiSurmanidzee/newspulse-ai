"""Read-side queries for articles. All functions take an AsyncSession (read-only role)
and return plain Pydantic models, so API routes stay thin."""

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import Select, and_, desc, func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import (
    Article,
    ArticleAnalysis,
    ArticleKeywordMatch,
    MonitoringKeyword,
    Source,
    Story,
    StoryArticle,
)
from app.schemas.api import (
    AnalysisOut,
    ArticleDetail,
    ArticleOut,
    RelatedArticle,
    SourceRef,
    StoryRef,
)


def latest_analysis_subquery():
    """One row per article: its most recent analysis (DISTINCT ON is Postgres-specific)."""
    return (
        select(ArticleAnalysis)
        .ext(distinct_on(ArticleAnalysis.article_id))
        .order_by(ArticleAnalysis.article_id, desc(ArticleAnalysis.created_at))
        .subquery("la")
    )


@dataclass
class ArticleFilters:
    q: str | None = None  # already a safe tsquery string (see query_parser)
    raw_q: str | None = None
    source: list[str] | None = None
    category: str | None = None
    sentiment: str | None = None
    language: str | None = None
    keyword: str | None = None
    date_from: datetime | None = None
    date_to: datetime | None = None
    story_id: int | None = None


SORTS = {"newest", "oldest", "relevance"}


def _base_query(f: ArticleFilters):
    la = latest_analysis_subquery()
    LA = aliased(ArticleAnalysis, la)
    stmt: Select = (
        select(Article, Source, LA).join(Source).outerjoin(LA, LA.article_id == Article.id)
    )
    conds = []
    rank = literal(0.0)
    if f.q:
        tsq = func.to_tsquery("simple", f.q)
        conds.append(
            or_(
                Article.search_vector.op("@@")(tsq),
                LA.search_vector.op("@@")(tsq),
                func.similarity(Article.title, f.raw_q or "") > 0.3,
            )
        )
        rank = (
            func.ts_rank(Article.search_vector, tsq) * 1.0
            + func.coalesce(func.ts_rank(LA.search_vector, tsq), 0) * 0.7
            + func.similarity(Article.title, f.raw_q or "") * 0.5
        )
    if f.source:
        conds.append(Source.slug.in_(f.source))
    if f.category:
        conds.append(LA.category == f.category)
    if f.sentiment:
        conds.append(LA.sentiment == f.sentiment)
    if f.language:
        conds.append(Article.language == f.language)
    if f.date_from:
        conds.append(Article.published_at >= f.date_from)
    if f.date_to:
        conds.append(Article.published_at < f.date_to)
    if f.keyword:
        conds.append(
            Article.id.in_(
                select(ArticleKeywordMatch.article_id)
                .join(MonitoringKeyword)
                .where(MonitoringKeyword.slug == f.keyword)
            )
        )
    if f.story_id:
        conds.append(
            Article.id.in_(
                select(StoryArticle.article_id).where(StoryArticle.story_id == f.story_id)
            )
        )
    if conds:
        stmt = stmt.where(and_(*conds))
    return stmt, rank, LA


async def list_articles(
    session: AsyncSession, f: ArticleFilters, sort: str, page: int, page_size: int
) -> tuple[list[ArticleOut], int]:
    stmt, rank, _ = _base_query(f)
    total = await session.scalar(select(func.count()).select_from(stmt.subquery()))
    if sort == "relevance" and f.q:
        # Relevance with a mild recency tie-breaker.
        stmt = stmt.add_columns(rank.label("rank")).order_by(
            desc("rank"), desc(Article.published_at)
        )
    elif sort == "oldest":
        stmt = stmt.add_columns(literal(None).label("rank")).order_by(Article.published_at)
    else:
        stmt = stmt.add_columns(literal(None).label("rank")).order_by(desc(Article.published_at))
    rows = (await session.execute(stmt.limit(page_size).offset((page - 1) * page_size))).all()
    ids = [r[0].id for r in rows]
    keywords = await _matched_keywords(session, ids)
    stories = await story_refs(session, ids)
    items = [
        to_article_out(a, s, an, keywords.get(a.id, []), rank=r, story=stories.get(a.id))
        for a, s, an, r in rows
    ]
    return items, total or 0


async def get_article(session: AsyncSession, article_id: int) -> ArticleDetail | None:
    stmt, _, _ = _base_query(ArticleFilters())
    row = (await session.execute(stmt.where(Article.id == article_id))).first()
    if not row:
        return None
    article, source, analysis = row
    keywords = await _matched_keywords(session, [article.id])
    stories = await story_refs(session, [article.id])
    base = to_article_out(
        article, source, analysis, keywords.get(article.id, []), story=stories.get(article.id)
    )
    related = await related_articles(session, analysis, article.id) if analysis else []
    return ArticleDetail(**base.model_dump(), related=related)


async def related_articles(
    session: AsyncSession, analysis: ArticleAnalysis, article_id: int, limit: int = 5
) -> list[RelatedArticle]:
    """Semantic neighbours via pgvector cosine distance on stored embeddings.
    No model runs in the API: vectors were computed by the processing job."""
    if analysis.embedding is None:
        return []
    distance = ArticleAnalysis.embedding.cosine_distance(analysis.embedding)
    rows = (
        await session.execute(
            select(Article, Source, (1 - distance).label("sim"))
            .join(ArticleAnalysis, ArticleAnalysis.article_id == Article.id)
            .join(Source)
            .where(Article.id != article_id, ArticleAnalysis.embedding.is_not(None))
            .order_by(distance)
            .limit(limit * 2)
        )
    ).all()
    seen, out = set(), []
    for a, s, sim in rows:
        if a.id in seen or sim < 0.35:
            continue
        seen.add(a.id)
        out.append(
            RelatedArticle(
                id=a.id,
                title=a.title,
                url=a.url,
                source=SourceRef(slug=s.slug, name=s.name),
                published_at=a.published_at,
                similarity=round(float(sim), 3),
            )
        )
    return out[:limit]


async def _matched_keywords(session: AsyncSession, ids: list[int]) -> dict[int, list[str]]:
    if not ids:
        return {}
    rows = await session.execute(
        select(ArticleKeywordMatch.article_id, MonitoringKeyword.term)
        .join(MonitoringKeyword)
        .where(ArticleKeywordMatch.article_id.in_(ids))
        .order_by(desc(ArticleKeywordMatch.relevance))
    )
    out: dict[int, list[str]] = {}
    for aid, term in rows:
        out.setdefault(aid, []).append(term)
    return out


def to_article_out(
    a: Article,
    s: Source,
    an: ArticleAnalysis | None,
    keywords: list[str],
    rank=None,
    story: StoryRef | None = None,
) -> ArticleOut:
    return ArticleOut(
        id=a.id,
        title=a.title,
        url=a.url,
        source=SourceRef(slug=s.slug, name=s.name),
        language=a.language,
        original_category=a.original_category,
        published_at=a.published_at,
        collected_at=a.collected_at,
        # Compliance: excerpts only where the publisher's terms allow it.
        excerpt=a.excerpt if s.display_excerpt else None,
        processing_status=a.processing_status.value,
        analysis=AnalysisOut(
            summary=an.summary,
            summary_method=an.summary_method,
            category=an.category,
            category_method=an.category_method,
            sentiment=an.sentiment,
            keywords=an.keywords or [],
            model_version=an.model_version,
            processed_at=an.created_at,
        )
        if an
        else None,
        matched_keywords=keywords,
        relevance=round(float(rank), 4) if rank is not None else None,
        story=story,
    )


async def story_refs(session: AsyncSession, article_ids: list[int]) -> dict[int, StoryRef]:
    """Listed stories (2+ articles) for a set of articles, for article cards."""
    if not article_ids:
        return {}
    rows = await session.execute(
        select(StoryArticle.article_id, Story.id, Story.article_count, Story.source_count)
        .join(Story, Story.id == StoryArticle.story_id)
        .where(StoryArticle.article_id.in_(article_ids), Story.article_count >= 2)
    )
    return {aid: StoryRef(id=sid, article_count=n, source_count=p) for aid, sid, n, p in rows.all()}


async def ping(session: AsyncSession) -> bool:
    await session.execute(text("SELECT 1"))
    return True
