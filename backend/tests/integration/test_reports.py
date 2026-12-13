"""Daily report, briefings and pruning against a real database."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.ai.providers import LLMResponse
from app.core.time import tbilisi_day_bounds_utc, tbilisi_today
from app.models import (
    Article,
    ArticleAnalysis,
    DailyReport,
    PreparedAnswer,
    ProcessingStatus,
    Source,
)
from app.services.reports import (
    BRIEFING_QUESTIONS,
    build_daily_report,
    prune_if_needed,
    refresh_briefings,
    select_developments,
)

pytestmark = pytest.mark.db


class ScriptedLLM:
    model_name = "stub-llm"

    def __init__(self, content: str):
        self.content = content
        self.calls = 0

    async def complete_json(self, messages, schema, max_tokens=400, temperature=0.2):
        self.calls += 1
        return LLMResponse(content=self.content, latency_ms=1)


@pytest.fixture
async def day_with_articles(seeded):
    day = tbilisi_today() - timedelta(days=1)
    start, _ = tbilisi_day_bounds_utc(day)
    async with seeded() as s:
        src = (await s.scalars(select(Source).where(Source.slug == "ipn_en"))).one()
        for i, (title, cat) in enumerate(
            [
                ("Tourism revenue hits record", "economy"),
                ("National Bank keeps rate", "finance"),
                ("Startup raises seed round", "technology"),
                ("Inflation slows in November", "economy"),
                ("Economy grows 7 percent", "economy"),
            ]
        ):
            a = Article(
                source_id=src.id,
                title=title,
                url=f"https://interpressnews.ge/en/article/{i}",
                canonical_url=f"https://interpressnews.ge/en/article/{i}",
                content_hash=f"r{i}",
                excerpt="Excerpt",
                language="en",
                published_at=start + timedelta(hours=2 + i),
                processing_status=ProcessingStatus.COMPLETED,
            )
            s.add(a)
            await s.flush()
            s.add(
                ArticleAnalysis(
                    article_id=a.id,
                    summary=f"{title} according to the report.",
                    summary_method="llm",
                    category=cat,
                    category_confidence=0.9,
                    category_method="embedding",
                    sentiment="neutral",
                    sentiment_method="llm",
                    keywords=["economy"],
                    language="en",
                    input_scope="lead",
                    model_version="m1",
                    latency_ms=1,
                )
            )
        await s.commit()
    return day


def test_select_developments_caps_categories():
    from datetime import UTC, datetime

    arts = [
        {
            "category": "economy",
            "score": 3 - i,
            "summary_method": "llm",
            "published_at": datetime(2026, 1, 1, tzinfo=UTC),
        }
        for i in range(4)
    ] + [
        {
            "category": "law",
            "score": 0,
            "summary_method": "none",
            "published_at": datetime(2026, 1, 1, tzinfo=UTC),
        }
    ]
    picked = select_developments(arts)
    assert [a["category"] for a in picked] == ["economy", "economy", "law"]


async def test_report_without_llm_has_stats_but_no_summary(seeded, day_with_articles):
    async with seeded() as s:
        report = await build_daily_report(s, day_with_articles, None, None)
    assert report.article_count == 5
    assert report.summary is None and report.summary_method == "none"
    assert report.payload["selection"] == "rule"
    assert {c["name"] for c in report.payload["categories"]} == {"economy", "finance", "technology"}
    # At most two economy stories among the developments.
    cats = [d["category"] for d in report.payload["developments"]]
    assert cats.count("economy") == 2


async def test_report_with_grounded_llm_summary_and_rebuild_is_idempotent(
    seeded, day_with_articles
):
    llm = ScriptedLLM(
        json.dumps(
            {
                "overview": "Economic news dominated the day [1]. The central bank held rates [2].",
                "developments": ["Rates were kept [2].", "Invented claim [99].", "No citation."],
            }
        )
    )
    async with seeded() as s:
        await build_daily_report(s, day_with_articles, llm, "stub|report-v1")
        report = await build_daily_report(s, day_with_articles, llm, "stub|report-v1")
        assert (await s.scalar(select(DailyReport.id).where(DailyReport.id != report.id))) is None
    assert report.summary_method == "llm"
    assert report.model_version == "stub|report-v1"
    assert report.payload["ai_developments"] == ["Rates were kept [2]."]
    # The Georgian overview is produced and validated the same way.
    assert report.payload["ka"]["overview"].endswith("[2].")
    assert report.payload["ka"]["developments"] == ["Rates were kept [2]."]


async def test_report_georgian_overview_is_omitted_when_ungrounded(seeded, day_with_articles):
    good = json.dumps(
        {"overview": "Economic news dominated the day [1].", "developments": ["Rates [2]."]}
    )
    bad = json.dumps({"overview": "მოგონილი ამბავი [42].", "developments": []})

    class TwoAnswers(ScriptedLLM):
        async def complete_json(self, messages, schema, max_tokens=400, temperature=0.2):
            georgian = "OUTPUT LANGUAGE: Georgian" in messages[-1]["content"]
            self.content = bad if georgian else good
            return await super().complete_json(messages, schema, max_tokens, temperature)

    async with seeded() as s:
        report = await build_daily_report(s, day_with_articles, TwoAnswers(good), "stub")
    assert report.summary_method == "llm"
    assert "ka" not in report.payload


async def test_report_rejects_ungrounded_summary(seeded, day_with_articles):
    llm = ScriptedLLM(
        json.dumps({"overview": "Totally made up story [42].", "developments": ["x [1]."]})
    )
    async with seeded() as s:
        report = await build_daily_report(s, day_with_articles, llm, "stub")
    assert report.summary is None and report.summary_method == "none"


async def test_report_skips_empty_day(seeded):
    async with seeded() as s:
        assert (
            await build_daily_report(s, tbilisi_today() - timedelta(days=400), None, None) is None
        )


async def test_briefings_store_grounded_answers_and_keep_old_on_failure(seeded, day_with_articles):
    good = ScriptedLLM(
        json.dumps({"answer": "The economy grew [1].", "cited": [1], "insufficient": False})
    )
    async with seeded() as s:
        outcome = await refresh_briefings(s, good, "stub|rag-v1")
        rows = (await s.scalars(select(PreparedAnswer))).all()
    assert set(outcome) == set(BRIEFING_QUESTIONS)
    assert "generative" in outcome.values()
    stored = {r.question_key: r for r in rows}
    gen = next(r for r in rows if r.mode == "generative")
    assert gen.answer == "The economy grew [1]." and gen.citations[0]["index"] == 1

    bad = ScriptedLLM(json.dumps({"answer": "Invented [7].", "cited": [7], "insufficient": False}))
    async with seeded() as s:
        outcome = await refresh_briefings(s, bad, "stub|rag-v1")
        again = {r.question_key: r for r in (await s.scalars(select(PreparedAnswer))).all()}
    assert outcome[gen.question_key] == "failed"
    assert again[gen.question_key].answer == stored[gen.question_key].answer


async def test_prune_only_above_threshold(seeded, day_with_articles):
    async with seeded() as s:
        assert (await prune_if_needed(s))["pruned"] == 0
        result = await prune_if_needed(s, max_bytes=1, keep_days=-1)
        excerpts = (await s.scalars(select(Article.excerpt))).all()
    assert result["db_bytes"] > 1
    assert all(e is None for e in excerpts)
