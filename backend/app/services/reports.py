"""Daily reports, prepared briefings and storage pruning (run by `app.jobs.report`).

What is AI and what is not (shown in the UI):
- statistics, trending keywords and the list of key developments are computed by
  SQL and fixed rules (`selection: "rule"` in the payload);
- the `summary` text is written by the local LLM from the day's stored summaries,
  and only kept if every citation points at one of the provided sources.
"""

import re
from collections import Counter
from datetime import date, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.ai.prompts import load_prompt
from app.ai.providers import LLMError, LLMProvider, extract_json
from app.ai.schemas import ReportSummary
from app.core.logging import get_logger
from app.core.time import tbilisi_day_bounds_utc, utcnow
from app.models import (
    Article,
    ArticleAnalysis,
    ArticleKeywordMatch,
    DailyReport,
    MonitoringKeyword,
    PreparedAnswer,
    Source,
)
from app.repositories.articles import latest_analysis_subquery
from app.schemas.api import Citation
from app.services.ai_search import generate_grounded_answer, retrieve, to_citations

log = get_logger(__name__)

MAX_DEVELOPMENTS = 8
MAX_PER_CATEGORY = 2
LLM_SOURCES = 12
_CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")

# Fixed questions answered daily by the local LLM (shown as "Prepared briefings").
BRIEFING_QUESTIONS: dict[str, str] = {
    "economy-week": "What were the main economic developments in Georgia this week?",
    "business-week": "What happened in Georgian business and investment this week?",
    "banking-week": "What is new in Georgian banking and finance this week?",
    "technology-week": "რა მოხდა ამ კვირაში ტექნოლოგიების სფეროში?",
}


def _cited(text_: str) -> set[int]:
    return {int(n) for group in _CITE.findall(text_) for n in group.split(",")}


async def _day_articles(session: AsyncSession, start: datetime, end: datetime) -> list[dict]:
    la = latest_analysis_subquery()
    LA = aliased(ArticleAnalysis, la)
    kw_score = (
        select(
            ArticleKeywordMatch.article_id,
            func.sum(ArticleKeywordMatch.relevance).label("score"),
            func.array_agg(MonitoringKeyword.term).label("terms"),
        )
        .join(MonitoringKeyword, MonitoringKeyword.id == ArticleKeywordMatch.keyword_id)
        .group_by(ArticleKeywordMatch.article_id)
        .subquery()
    )
    rows = await session.execute(
        select(
            Article.id,
            Article.title,
            Article.url,
            Article.published_at,
            Source.name,
            Source.slug,
            LA.summary,
            LA.summary_method,
            LA.category,
            LA.sentiment,
            LA.keywords,
            func.coalesce(kw_score.c.score, 0).label("score"),
            kw_score.c.terms,
        )
        .join(Source, Source.id == Article.source_id)
        .outerjoin(LA, LA.article_id == Article.id)
        .outerjoin(kw_score, kw_score.c.article_id == Article.id)
        .where(Article.published_at >= start, Article.published_at < end)
        .order_by(Article.published_at.desc())
    )
    return [dict(r._mapping) for r in rows]


def select_developments(articles: list[dict]) -> list[dict]:
    """Rule: rank by monitored-keyword relevance, then by having an LLM summary, then
    recency; keep at most two stories per category so one topic cannot fill the list."""
    ranked = sorted(
        articles,
        key=lambda a: (a["score"], a["summary_method"] == "llm", a["published_at"]),
        reverse=True,
    )
    picked: list[dict] = []
    per_cat: Counter[str] = Counter()
    for a in ranked:
        cat = a["category"] or "uncategorized"
        if per_cat[cat] >= MAX_PER_CATEGORY:
            continue
        per_cat[cat] += 1
        picked.append(a)
        if len(picked) == MAX_DEVELOPMENTS:
            break
    return picked


def build_payload(articles: list[dict], developments: list[dict]) -> dict:
    def count(values) -> list[dict]:
        return [{"name": k, "count": v} for k, v in Counter(values).most_common()]

    keywords = Counter(t for a in articles for t in (a["terms"] or []))
    ai_keywords = Counter(k.lower() for a in articles for k in (a["keywords"] or []))
    return {
        "selection": "rule",
        "developments": [
            {
                "index": n,
                "article_id": a["id"],
                "title": a["title"],
                "url": a["url"],
                "source": a["name"],
                "published_at": a["published_at"].isoformat(),
                "category": a["category"],
                "summary": a["summary"],
                "summary_method": a["summary_method"],
            }
            for n, a in enumerate(developments, start=1)
        ],
        "sources": count(a["name"] for a in articles),
        "categories": count(a["category"] for a in articles if a["category"]),
        "sentiment": count(a["sentiment"] for a in articles if a["sentiment"]),
        "keywords": [{"name": k, "count": v} for k, v in keywords.most_common(10)],
        "ai_keywords": [{"name": k, "count": v} for k, v in ai_keywords.most_common(10) if v > 1],
    }


REPORT_PROMPT = "daily_report_v2"
# Output languages of the AI overview: English is stored in the report columns, the
# others in payload[<code>] = {"overview", "developments"}.
REPORT_LANGUAGES = {"en": "English", "ka": "Georgian (ქართული)"}
# Georgian script costs roughly 3-4x the tokens of English for the same text, so a
# budget sized for English truncates the JSON mid-string.
SUMMARY_MAX_TOKENS = 700
SUMMARY_MAX_TOKENS_NON_LATIN = 2400


async def summarize_day(
    llm: LLMProvider, day: date, developments: list[dict], language: str = "English"
) -> ReportSummary | None:
    sources = [d for d in developments if d["summary"]][:LLM_SOURCES]
    if len(sources) < 2:
        return None
    lines = "\n".join(
        f"[{d['index']}] {d['source']}: {d['title']}. {d['summary']}" for d in sources
    )
    prompt = load_prompt(REPORT_PROMPT)
    messages = prompt.build_messages(language=language, date=day.isoformat(), sources=lines)
    try:
        budget = SUMMARY_MAX_TOKENS if language == "English" else SUMMARY_MAX_TOKENS_NON_LATIN
        resp = await llm.complete_json(
            messages, ReportSummary.model_json_schema(), max_tokens=budget
        )
        summary = ReportSummary.model_validate(extract_json(resp.content))
    except (LLMError, ValidationError, ValueError) as exc:
        log.warning("report.summary_failed", language=language, error=str(exc)[:200])
        return None
    valid = {d["index"] for d in sources}
    if not _cited(summary.overview) or not _cited(summary.overview) <= valid:
        log.warning("report.summary_ungrounded", language=language)
        return None
    summary.developments = [
        line for line in summary.developments if _cited(line) and _cited(line) <= valid
    ]
    return summary


async def build_daily_report(
    session: AsyncSession, day: date, llm: LLMProvider | None, model_version: str | None
) -> DailyReport | None:
    start, end = tbilisi_day_bounds_utc(day)
    articles = await _day_articles(session, start, end)
    if not articles:
        log.info("report.no_articles", day=str(day))
        return None
    developments = select_developments(articles)
    payload = build_payload(articles, developments)
    summary = None
    if llm:
        summary = await summarize_day(llm, day, payload["developments"], REPORT_LANGUAGES["en"])
        # Other languages only when the English overview passed, so the report's
        # model_version and summary_method describe every language shown.
        for code, language in REPORT_LANGUAGES.items():
            if code == "en" or summary is None:
                continue
            translated = await summarize_day(llm, day, payload["developments"], language)
            if translated:  # validated like the English one; omitted when ungrounded
                payload[code] = {
                    "overview": translated.overview,
                    "developments": translated.developments,
                }
    if summary:
        payload["ai_developments"] = summary.developments
    values = {
        "report_date": day,
        "generated_at": utcnow(),
        "article_count": len(articles),
        "summary": summary.overview if summary else None,
        "summary_method": "llm" if summary else "none",
        "model_version": model_version if summary else None,
        "payload": payload,
    }
    stmt = insert(DailyReport).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[DailyReport.report_date],
        set_={k: stmt.excluded[k] for k in values if k != "report_date"},
    )
    await session.execute(stmt)
    await session.commit()
    return await session.scalar(select(DailyReport).where(DailyReport.report_date == day))


async def refresh_briefings(
    session: AsyncSession, llm: LLMProvider, model_version: str, days: int = 7
) -> dict[str, str]:
    """Answer the fixed questions with grounded RAG; keep the previous briefing if the
    model fails, so a bad run never replaces a good answer with nothing."""
    outcome: dict[str, str] = {}
    window_end = utcnow()
    for key, question in BRIEFING_QUESTIONS.items():
        items, _, date_from = await retrieve(session, question, days)
        citations: list[Citation] = to_citations(items)
        if not citations:
            answer, mode, used = None, "insufficient", []
        else:
            grounded = await generate_grounded_answer(llm, question, citations)
            if grounded is None:
                outcome[key] = "failed"
                continue
            mode = "insufficient" if grounded.insufficient else "generative"
            answer = grounded.answer
            used = [c for c in citations if c.index in grounded.cited] or citations
        values = {
            "question_key": key,
            "question": question,
            "answer": answer,
            "mode": mode,
            "citations": [c.model_dump(mode="json") for c in used],
            "model_version": model_version,
            "window_start": date_from or window_end - timedelta(days=days),
            "window_end": window_end,
            "generated_at": utcnow(),
        }
        stmt = insert(PreparedAnswer).values(**values)
        stmt = stmt.on_conflict_do_update(
            index_elements=[PreparedAnswer.question_key],
            set_={k: stmt.excluded[k] for k in values if k != "question_key"},
        )
        await session.execute(stmt)
        await session.commit()
        outcome[key] = mode
    # Questions removed from the code should disappear from the UI.
    await session.execute(
        delete(PreparedAnswer).where(PreparedAnswer.question_key.not_in(BRIEFING_QUESTIONS))
    )
    await session.commit()
    return outcome


async def prune_if_needed(
    session: AsyncSession, max_bytes: int = 800 * 1024**2, keep_days: int = 180
) -> dict:
    """Stay inside Neon's free 1 GB: once the database passes `max_bytes`, drop the
    bulky parts (embeddings, excerpts) of old articles. Metadata and summaries stay."""
    size = await session.scalar(text("SELECT pg_database_size(current_database())"))
    if size is None or size < max_bytes:
        return {"db_bytes": size, "pruned": 0}
    cutoff = utcnow() - timedelta(days=keep_days)
    old_ids = select(Article.id).where(Article.published_at < cutoff)
    r1 = await session.execute(
        update(ArticleAnalysis)
        .where(ArticleAnalysis.article_id.in_(old_ids), ArticleAnalysis.embedding.is_not(None))
        .values(embedding=None)
    )
    await session.execute(
        update(Article)
        .where(Article.published_at < cutoff, Article.excerpt.is_not(None))
        .values(excerpt=None)
    )
    await session.commit()
    log.warning("prune.done", db_bytes=size, analyses=r1.rowcount)
    return {"db_bytes": size, "pruned": r1.rowcount}
