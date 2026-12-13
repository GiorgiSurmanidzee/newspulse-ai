"""REST API integration tests (real PostgreSQL, ASGI in-process transport)."""

from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.time import utcnow
from app.models import (
    Article,
    ArticleAnalysis,
    ArticleKeywordMatch,
    CollectionRun,
    DailyReport,
    MonitoringKeyword,
    ProcessingStatus,
    RunStatus,
    Source,
)

pytestmark = pytest.mark.db


@pytest.fixture
async def client(seeded):
    from app.core.security import limiter
    from app.main import create_app

    app = create_app()
    app.state.llm = None
    limiter.reset()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


@pytest.fixture
async def data(seeded, embedder):
    now = utcnow()
    async with seeded() as s:
        sources = {src.slug: src for src in (await s.scalars(select(Source))).all()}
        kw = (
            await s.scalars(select(MonitoringKeyword).where(MonitoringKeyword.slug == "tourism"))
        ).one()
        rows = [
            ("bm_ge", "ტურიზმის რეკორდი საქართველოში", "ka", "economy", "positive", 1),
            ("bm_ge", "Bitcoin price recovered", "en", "finance", "positive", 2),
            ("ipn_en", "Tourism numbers in Batumi grew", "en", "economy", "neutral", 3),
            ("geostat_en", "Consumer Price Index (November)", "en", "economy", None, 30),
        ]
        articles = []
        for i, (slug, title, lang, cat, sent, hours) in enumerate(rows):
            a = Article(
                source_id=sources[slug].id,
                title=title,
                url=f"https://example.ge/{i}",
                canonical_url=f"https://example.ge/{i}",
                content_hash=f"h{i}",
                excerpt=f"Publisher excerpt {i}",
                language=lang,
                published_at=now - timedelta(hours=hours),
                processing_status=ProcessingStatus.COMPLETED,
                processing_attempts=1,
            )
            s.add(a)
            await s.flush()
            s.add(
                ArticleAnalysis(
                    article_id=a.id,
                    summary=f"Summary about {title}",
                    summary_method="llm",
                    category=cat,
                    category_confidence=0.8,
                    category_method="embedding",
                    sentiment=sent,
                    sentiment_method="llm" if sent else None,
                    keywords=["bitcoin"] if "Bitcoin" in title else ["tourism"],
                    language=lang,
                    input_scope="lead",
                    model_version="m1",
                    latency_ms=5,
                    embedding=embedder.embed_passages([title])[0],
                )
            )
            articles.append(a)
        s.add(
            ArticleKeywordMatch(
                article_id=articles[0].id,
                keyword_id=kw.id,
                mention_count=2,
                in_title=True,
                relevance=1.0,
            )
        )
        s.add(
            ArticleKeywordMatch(
                article_id=articles[2].id,
                keyword_id=kw.id,
                mention_count=1,
                in_title=True,
                relevance=0.5,
            )
        )
        s.add(
            CollectionRun(
                job_type="pipeline",
                trigger="schedule",
                status=RunStatus.SUCCESS,
                started_at=now - timedelta(minutes=30),
                finished_at=now,
                duration_ms=1000,
                articles_discovered=10,
                articles_inserted=4,
                duplicates_skipped=6,
                details={"bm_ge": {"status": "ok"}, "ipn_en": {"status": "failed"}},
            )
        )
        s.add(
            DailyReport(
                report_date=date(2026, 12, 11),
                article_count=4,
                summary="Overview",
                summary_method="llm",
                model_version="m1",
                payload={"developments": [{"title": "Tourism record", "citations": []}]},
            )
        )
        await s.commit()
        return [a.id for a in articles]


async def test_health_does_not_touch_database(client):
    r = await client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"
    assert r.headers["x-content-type-options"] == "nosniff"


async def test_openapi_and_docs_available(client):
    assert (await client.get("/docs")).status_code == 200
    assert (await client.get("/redoc")).status_code == 200
    spec = (await client.get("/openapi.json")).json()
    assert "/api/v1/articles" in spec["paths"]
    assert "/api/v1/ai/search" in spec["paths"]


async def test_dashboard_reflects_stored_data(client, data):
    r = await client.get("/api/v1/dashboard")
    assert r.status_code == 200
    d = r.json()
    assert d["total_articles"] == 4
    assert d["analyzed_articles"] == 4
    assert d["collection_success_rate"] == 100.0
    assert len(d["coverage"]) == 14
    assert d["latest_run"]["articles_inserted"] == 4
    assert {k["slug"] for k in d["trending_keywords"]} == {"tourism"}
    assert r.headers["cache-control"] == "public, max-age=60"


async def test_articles_pagination_filters_and_excerpt_policy(client, data):
    r = await client.get("/api/v1/articles", params={"page_size": 2})
    body = r.json()
    assert body["total"] == 4 and body["pages"] == 2 and len(body["items"]) == 2
    newest = body["items"][0]
    assert newest["title"] == "ტურიზმის რეკორდი საქართველოში"
    assert newest["excerpt"] is None  # bm.ge terms: no excerpt display
    assert newest["analysis"]["summary_method"] == "llm"
    assert newest["matched_keywords"] == ["Tourism"]

    geostat = (await client.get("/api/v1/articles", params={"source": "geostat_en"})).json()[
        "items"
    ][0]
    assert geostat["excerpt"] == "Publisher excerpt 3"  # Geostat permits reuse

    r = await client.get("/api/v1/articles", params={"category": "finance"})
    assert [a["title"] for a in r.json()["items"]] == ["Bitcoin price recovered"]
    r = await client.get("/api/v1/articles", params={"keyword": "tourism", "sort": "oldest"})
    assert r.json()["items"][0]["title"] == "Tourism numbers in Batumi grew"


async def test_georgian_prefix_search(client, data):
    # "ტურიზმი" (nominative) must find "ტურიზმის" (genitive) in the title.
    r = await client.get("/api/v1/search", params={"q": "ტურიზმი"})
    titles = [a["title"] for a in r.json()["items"]]
    assert "ტურიზმის რეკორდი საქართველოში" in titles
    r = await client.get("/api/v1/articles", params={"q": "tourism", "sort": "relevance"})
    assert r.json()["items"][0]["relevance"] > 0


async def test_article_detail_and_404(client, data):
    r = await client.get(f"/api/v1/articles/{data[0]}")
    assert r.status_code == 200
    assert "related" in r.json()
    r = await client.get("/api/v1/articles/999999")
    assert r.status_code == 404
    assert r.json() == {"error": {"code": "not_found", "message": "Article not found"}}


async def test_validation_errors_use_envelope(client):
    r = await client.get("/api/v1/articles", params={"page_size": 500})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    r = await client.get("/api/v1/articles", params={"category": "weather"})
    assert r.status_code == 422
    r = await client.get("/api/v1/articles/abc")
    assert r.status_code == 422


async def test_sources_status_from_last_run(client, data):
    sources = {s["slug"]: s for s in (await client.get("/api/v1/sources")).json()}
    assert sources["bm_ge"]["status"] == "operational"
    assert sources["ipn_en"]["status"] == "failing"
    assert sources["bm_ge"]["article_count"] == 2
    assert sources["geostat_en"]["display_excerpt"] is True


async def test_keywords_detail_and_watchlist(client, data):
    kws = {k["slug"]: k for k in (await client.get("/api/v1/keywords")).json()}
    assert kws["tourism"]["total_mentions"] == 3 and kws["tourism"]["article_count"] == 2
    d = (await client.get("/api/v1/keywords/tourism")).json()
    assert len(d["history"]) == 30 and sum(p["count"] for p in d["history"]) == 3
    assert len(d["articles"]) == 2
    assert (await client.get("/api/v1/keywords/nope")).status_code == 404
    w = (await client.get("/api/v1/keywords/watch", params={"terms": ["bitcoin"]})).json()
    assert w[0]["article_count"] == 1


async def test_analytics(client, data):
    a = (await client.get("/api/v1/analytics", params={"days": 7})).json()
    assert a["total_articles"] == 4
    assert {c["name"] for c in a["categories"]} == {"economy", "finance"}
    assert sum(s["count"] for s in a["sentiment"]) == 3


async def test_reports_and_runs(client, data):
    reports = (await client.get("/api/v1/reports")).json()
    assert reports["items"][0]["headline"] == "Tourism record"
    rid = reports["items"][0]["id"]
    assert (await client.get(f"/api/v1/reports/{rid}")).json()["summary"] == "Overview"
    runs = (await client.get("/api/v1/collection-runs")).json()
    assert runs["total"] == 1
    detail = (await client.get(f"/api/v1/collection-runs/{runs['items'][0]['id']}")).json()
    assert detail["errors"] == []


async def test_ai_search_is_extractive_without_llm(client, data):
    r = await client.post(
        "/api/v1/ai/search", json={"question": "What happened with tourism this week?"}
    )
    body = r.json()
    assert r.status_code == 200
    assert body["mode"] == "extractive"
    assert body["answer"] is None  # never present extractive results as a generated answer
    assert body["citations"] and body["citations"][0]["url"].startswith("https://")
    assert "tourism" in body["interpreted_terms"]


async def test_ai_search_insufficient(client, data):
    r = await client.post("/api/v1/ai/search", json={"question": "volcano eruption on Mars"})
    assert r.json()["mode"] == "insufficient"


async def test_ai_search_generative_with_grounding_check(client, data):
    class FakeLLM:
        model_name = "fake"

        def __init__(self, content):
            self.content = content

        async def complete_json(self, *a, **k):
            from app.ai.providers import LLMResponse

            return LLMResponse(content=self.content, latency_ms=1)

    client._transport.app.state.llm = FakeLLM('{"answer": "Tourism grew [1].", "cited": [1]}')
    r = (await client.post("/api/v1/ai/search", json={"question": "tourism"})).json()
    assert r["mode"] == "generative" and r["answer"] == "Tourism grew [1]." and r["model"] == "fake"

    # Citing a source that was not retrieved => answer rejected, falls back to extractive.
    client._transport.app.state.llm = FakeLLM('{"answer": "Made up [42].", "cited": [42]}')
    r = (await client.post("/api/v1/ai/search", json={"question": "tourism"})).json()
    assert r["mode"] == "extractive" and r["answer"] is None


async def test_ai_search_rate_limit_and_validation(client, data):
    assert (await client.post("/api/v1/ai/search", json={"question": "x"})).status_code == 422
    codes = [
        (await client.post("/api/v1/ai/search", json={"question": "tourism"})).status_code
        for _ in range(11)
    ]
    assert codes[:10] == [200] * 10 and codes[10] == 429


async def test_admin_requires_token(client):
    r = await client.post("/api/v1/admin/jobs/collect")
    assert r.status_code == 401
    r = await client.post("/api/v1/admin/jobs/collect", headers={"X-Admin-Token": "wrong"})
    assert r.status_code == 401


async def test_cors_only_allows_configured_origin(client):
    ok = await client.options(
        "/api/v1/sources",
        headers={"Origin": "http://testserver", "Access-Control-Request-Method": "GET"},
    )
    assert ok.headers.get("access-control-allow-origin") == "http://testserver"
    bad = await client.options(
        "/api/v1/sources",
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"},
    )
    assert "access-control-allow-origin" not in bad.headers


async def test_rate_limit_cannot_be_bypassed_with_spoofed_forwarded_for(client, data):
    codes = []
    for i in range(11):
        r = await client.post(
            "/api/v1/ai/search",
            json={"question": "tourism"},
            # Client-controlled first hop changes; the proxy-appended last hop does not.
            headers={"X-Forwarded-For": f"10.0.0.{i}, 203.0.113.7"},
        )
        codes.append(r.status_code)
    assert codes[-1] == 429


async def test_runs_sort_by_allowlisted_columns(client, data, seeded):
    now = utcnow()
    async with seeded() as s:
        for minutes, duration, errors in ((10, 5000, 3), (20, None, 0)):
            s.add(
                CollectionRun(
                    job_type="collect",
                    trigger="manual",
                    status=RunStatus.PARTIAL if errors else RunStatus.RUNNING,
                    started_at=now - timedelta(minutes=minutes),
                    duration_ms=duration,
                    error_count=errors,
                )
            )
        await s.commit()

    async def ids(**params):
        r = await client.get("/api/v1/collection-runs", params=params)
        assert r.status_code == 200
        return [(i["duration_ms"], i["error_count"]) for i in r.json()["items"]]

    # default: newest first
    assert await ids() == [(5000, 3), (None, 0), (1000, 0)]
    # the sort applies to all runs, not one page; unfinished runs (no duration) come last
    assert await ids(sort="duration_ms", order="asc") == [(1000, 0), (5000, 3), (None, 0)]
    assert await ids(sort="duration_ms", order="desc") == [(5000, 3), (1000, 0), (None, 0)]
    assert (await ids(sort="error_count", page_size=1))[0] == (5000, 3)
    # anything outside the allowlist is rejected, never passed to SQL
    bad = await client.get("/api/v1/collection-runs", params={"sort": "message; drop table x"})
    assert bad.status_code == 422
    assert (await client.get("/api/v1/collection-runs", params={"order": "up"})).status_code == 422
