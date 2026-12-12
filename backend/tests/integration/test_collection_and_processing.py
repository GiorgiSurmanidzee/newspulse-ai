"""Collection and processing workflows against a real PostgreSQL database."""

import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text, update

from app.ai.pipeline import ArticleAnalyzer
from app.ai.providers import LLMResponse
from app.collectors.base import BaseCollector, CollectedArticle, DiscoveredItem
from app.collectors.registry import SOURCES_BY_SLUG
from app.models import (
    Article,
    ArticleAnalysis,
    ArticleKeywordMatch,
    CollectionError,
    CollectionRun,
    ProcessingStatus,
    RunStatus,
)
from app.services.collection import collect_all
from app.services.processing import claim_batch, process_articles, recover_stale
from app.services.runs import RunRecorder

pytestmark = pytest.mark.db
NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)


def fake_collector(slug: str, items: list[DiscoveredItem], fail_discover=False, fail_urls=()):
    class Fake(BaseCollector):
        hosts = frozenset({"example.ge"})

        async def discover(self):
            if fail_discover:
                raise RuntimeError("listing is down")
            return items

        async def fetch_detail(self, item):
            if item.url in fail_urls:
                raise ValueError("bad page")
            return CollectedArticle(
                url=item.url,
                title=item.title,
                published_at=item.published_at or NOW,
                excerpt=f"Excerpt for {item.title}",
                lead_text="L" * 300,
            )

    Fake.slug = slug
    return Fake


def spec_with(slug, collector):
    from dataclasses import replace

    return replace(SOURCES_BY_SLUG[slug], collector=collector)


def item(n: int, title: str | None = None) -> DiscoveredItem:
    return DiscoveredItem(
        url=f"https://example.ge/news/{n}/?utm_source=x",
        title=title or f"Story {n}",
        published_at=NOW,
    )


async def run_collect(sm, specs):
    run = await RunRecorder(sm, "collect", "local").start()
    leads = await collect_all(sm, http=None, specs=specs, run=run, max_items=25, lead_chars=1500)
    status = await run.finish()
    return run, leads, status


async def test_collect_inserts_dedupes_and_isolates_failures(seeded):
    ok = spec_with(
        "bm_ge",
        fake_collector(
            "bm_ge",
            [item(1), item(2), item(3)],
            fail_urls={"https://example.ge/news/3/?utm_source=x"},
        ),
    )
    broken = spec_with("ipn_en", fake_collector("ipn_en", [], fail_discover=True))

    run, leads, status = await run_collect(seeded, [ok, broken])

    assert status == RunStatus.PARTIAL
    assert run.stats == {"discovered": 3, "inserted": 2, "duplicates": 0}
    assert len(leads) == 2 and all(len(v) == 300 for v in leads.values())
    assert run.details["bm_ge"]["status"] == "partial"
    assert run.details["ipn_en"]["status"] == "failed"
    async with seeded() as s:
        stages = sorted((await s.scalars(select(CollectionError.stage))).all())
        assert stages == ["detail", "discover"]
        urls = (await s.scalars(select(Article.canonical_url))).all()
        assert set(urls) == {"https://example.ge/news/1", "https://example.ge/news/2"}
        # Lead text is never persisted: no column holds it.
        assert "L" * 300 not in json.dumps(
            [a.excerpt for a in (await s.scalars(select(Article))).all()]
        )

    # Second run: everything already known => duplicates, no inserts.
    run2, leads2, status2 = await run_collect(seeded, [ok])
    # Items 1 and 2 are duplicates (no page fetch); item 3 still fails and is retried next time.
    assert run2.stats == {"discovered": 3, "inserted": 0, "duplicates": 2}
    assert leads2 == {}
    assert status2 == RunStatus.PARTIAL


async def test_same_content_under_new_url_is_a_duplicate(seeded):
    a = spec_with("bm_ge", fake_collector("bm_ge", [item(1, "Same headline")]))
    b = spec_with("forbes_ge", fake_collector("forbes_ge", [item(99, "Same headline")]))
    await run_collect(seeded, [a])
    run, _, _ = await run_collect(seeded, [b])
    assert run.stats["inserted"] == 0 and run.stats["duplicates"] == 1


class StubLLM:
    model_name = "stub-llm"

    def __init__(self, outputs):
        self.outputs = list(outputs)
        self.calls = 0

    async def complete_json(self, messages, schema, max_tokens=400, temperature=0.2):
        self.calls += 1
        out = self.outputs.pop(0) if self.outputs else self.last
        self.last = out
        return LLMResponse(content=out, latency_ms=1)


GOOD = json.dumps(
    {
        "summary": "Tourism in Georgia reached a record number of visitors this year.",
        "keywords": ["tourism", "record"],
        "category": "economy",
        "sentiment": "positive",
    }
)


async def insert_pending(sm, n=3):
    spec = spec_with(
        "bm_ge", fake_collector("bm_ge", [item(i, f"Tourism story {i}") for i in range(n)])
    )
    _, leads, _ = await run_collect(sm, [spec])
    return leads


async def test_processing_completes_and_matches_keywords(seeded, embedder):
    leads = await insert_pending(seeded, 2)
    analyzer = ArticleAnalyzer(embedder, llm=StubLLM([GOOD]))
    run = await RunRecorder(seeded, "process", "local").start()
    await process_articles(
        seeded, analyzer, run, batch_size=10, max_attempts=3, stale_minutes=30, leads=leads
    )
    await run.finish()
    assert run.stats["analyses_completed"] == 2
    async with seeded() as s:
        statuses = (await s.scalars(select(Article.processing_status))).all()
        assert set(statuses) == {ProcessingStatus.COMPLETED}
        analysis = (await s.scalars(select(ArticleAnalysis))).first()
        assert analysis.summary_method == "llm" and analysis.sentiment == "positive"
        assert analysis.model_version.startswith(
            f"stub-llm|hash-embedder|{analyzer.prompt.version}"
        )
        assert len(analysis.embedding) == 384
        assert await s.scalar(select(func.count()).select_from(ArticleKeywordMatch)) >= 2


async def test_invalid_llm_output_retries_once_then_fails(seeded, embedder):
    leads = await insert_pending(seeded, 1)
    llm = StubLLM(['{"summary": "x"}', "not json"])
    analyzer = ArticleAnalyzer(embedder, llm=llm)
    run = await RunRecorder(seeded, "process", "local").start()
    await process_articles(
        seeded, analyzer, run, batch_size=10, max_attempts=3, stale_minutes=30, leads=leads
    )
    assert llm.calls == 2
    async with seeded() as s:
        art = (await s.scalars(select(Article))).one()
        assert art.processing_status == ProcessingStatus.FAILED
        assert art.processing_attempts == 1
        assert "validation" in art.processing_error


async def test_failed_articles_are_retried_until_max_attempts(seeded):
    await insert_pending(seeded, 1)
    async with seeded() as s:
        await s.execute(
            update(Article).values(processing_status=ProcessingStatus.FAILED, processing_attempts=3)
        )
        await s.commit()
        assert await claim_batch(s, 10, max_attempts=3) == []
        await s.execute(update(Article).values(processing_attempts=2))
        await s.commit()
        assert len(await claim_batch(s, 10, max_attempts=3)) == 1


async def test_stale_processing_rows_are_recovered(seeded):
    """Simulated crash: rows left in 'processing' by a killed runner."""
    await insert_pending(seeded, 2)
    async with seeded() as s:
        ids = await claim_batch(s, 10, max_attempts=3)
        assert len(ids) == 2
        old = datetime.now(UTC) - timedelta(minutes=45)
        await s.execute(
            update(Article).where(Article.id == ids[0]).values(processing_started_at=old)
        )
        await s.execute(
            update(Article)
            .where(Article.id == ids[1])
            .values(processing_started_at=old, processing_attempts=3)
        )
        await s.commit()
        # Nothing claimable while rows are 'processing'.
        assert await claim_batch(s, 10, max_attempts=3) == []
        assert await recover_stale(s, stale_minutes=30, max_attempts=3) == 2
        rows = {a.id: a for a in (await s.scalars(select(Article))).all()}
        assert rows[ids[0]].processing_status == ProcessingStatus.PENDING
        assert rows[ids[1]].processing_status == ProcessingStatus.FAILED
        assert rows[ids[1]].processing_error == "stale_processing_timeout"


async def test_concurrent_claims_never_overlap(seeded):
    await insert_pending(seeded, 4)
    async with seeded() as s1, seeded() as s2:
        a = await claim_batch(s1, 2, max_attempts=3)
        b = await claim_batch(s2, 10, max_attempts=3)
    assert len(a) == 2 and len(b) == 2 and not set(a) & set(b)


async def test_interrupted_runs_are_closed(seeded):
    async with seeded() as s:
        s.add(
            CollectionRun(
                job_type="pipeline",
                trigger="schedule",
                status=RunStatus.RUNNING,
                started_at=datetime.now(UTC) - timedelta(hours=3),
                details={},
            )
        )
        await s.commit()
    await RunRecorder(seeded, "collect", "local").start()
    async with seeded() as s:
        statuses = (await s.scalars(select(CollectionRun.status).order_by(CollectionRun.id))).all()
    assert statuses == [RunStatus.FAILED, RunStatus.RUNNING]


async def test_read_only_role_cannot_write(seeded):
    async with seeded() as s:
        await s.execute(text("SET ROLE newspulse_ro"))
        assert await s.scalar(select(func.count()).select_from(Article)) == 0
        with pytest.raises(Exception, match="permission denied"):
            await s.execute(text("DELETE FROM articles"))
        await s.rollback()


async def test_time_budget_leaves_unclaimed_articles_pending(seeded, embedder):
    leads = await insert_pending(seeded, 3)
    llm = StubLLM([GOOD])
    run = await RunRecorder(seeded, "process", "local").start()
    await process_articles(
        seeded,
        ArticleAnalyzer(embedder, llm=llm),
        run,
        batch_size=10,
        max_attempts=3,
        stale_minutes=30,
        leads=leads,
        time_budget_seconds=1e-9,  # already spent before the first claim
    )
    assert llm.calls == 0
    assert run.details["processing"]["time_budget_reached"] is True
    async with seeded() as s:
        arts = (await s.scalars(select(Article))).all()
    assert {a.processing_status for a in arts} == {ProcessingStatus.PENDING}
    assert {a.processing_attempts for a in arts} == {0}  # no attempt was used
