"""Story Intelligence: clustering job + read API (real PostgreSQL)."""

import json
import re
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
import numpy as np
import pytest
from sqlalchemy import func, select, text

from app.ai.providers import LLMResponse
from app.core.time import utcnow
from app.models import (
    Article,
    ArticleClusterVector,
    ProcessingStatus,
    Source,
    Story,
    StoryAnalysis,
    StoryArticle,
)
from app.services.stories import ClusterParams, cluster_new_articles, vector_label
from app.services.story_analysis import analyse_stories

pytestmark = pytest.mark.db

PARAMS = ClusterParams(threshold=0.5, cos_floor=0.3, anchor_floor=0.2, lexical_weight=0.4)
_KA = re.compile(r"[Ⴀ-ჿ]")


class EventEmbedder:
    """Vectors with a large per-language component (as real models have) plus one
    direction per event marker "E<n>" or a unique direction for anything else."""

    model_name = "test/event-embedder"

    def __init__(self) -> None:
        self.calls = 0
        self._other = 0

    def embed_queries(self, texts):
        self.calls += len(texts)
        out = []
        for t in texts:
            v = np.zeros(384)
            v[0 if _KA.search(t) else 1] = 3.0  # shared language component
            m = re.search(r"E(\d+)", t)
            if m:
                v[10 + int(m.group(1))] = 2.0
            else:
                self._other += 1
                v[100 + self._other] = 2.0
            out.append((v / np.linalg.norm(v)).tolist())
        return out


async def _add_articles(sm, rows):
    """rows: (source slug, title, language, hours ago)."""
    now = utcnow()
    async with sm() as s:
        sources = {src.slug: src for src in (await s.scalars(select(Source))).all()}
        n = (await s.scalar(select(func.count(Article.id)))) or 0
        ids = []
        for i, (slug, title, lang, hours) in enumerate(rows, start=n):
            a = Article(
                source_id=sources[slug].id,
                title=title,
                url=f"https://example.ge/s{i}",
                canonical_url=f"https://example.ge/s{i}",
                content_hash=f"story-{i}",
                excerpt=None,
                language=lang,
                published_at=now - timedelta(hours=hours),
                processing_status=ProcessingStatus.COMPLETED,
                processing_attempts=1,
            )
            s.add(a)
            await s.flush()
            ids.append(a.id)
        await s.commit()
        return ids


FILLERS = [("geostat_en", f"Statistical release number {k}", "en", 40 + k) for k in range(3)] + [
    ("bm_ge", f"ბიზნეს სიახლე ნომერი {k}", "ka", 40 + k) for k in range(3)
]


@pytest.fixture
async def clustered(seeded):
    emb = EventEmbedder()
    ids = await _add_articles(
        seeded,
        [
            *FILLERS,
            # E1: one event, three articles, two publishers (IPN KA + EN are one outlet)
            ("bm_ge", "ქედაში მაღაზიის სახურავი ჩაინგრა E1", "ka", 10),
            ("ipn_ka", "ქედის მაღაზიაში სახურავის ჩამონგრევა E1", "ka", 9),
            ("ipn_en", "Shop roof collapses in Keda E1", "en", 8),
            # E2: one publisher only
            ("ipn_ka", "პარლამენტმა კანონი მიიღო E2", "ka", 7),
            ("ipn_ka", "პარლამენტში კანონის მიღება E2", "ka", 6),
        ],
    )
    stats = await cluster_new_articles(seeded, emb, PARAMS, center_min_vectors=3)
    return seeded, emb, ids, stats


async def test_clustering_groups_events_and_counts_publishers(clustered):
    sm, emb, ids, stats = clustered
    assert stats == {
        "clustered": 11,
        "new_stories": 8,
        "joined": 3,
        "embedded": 11,
        "deferred": 0,
    }
    e1, e2 = ids[6:9], ids[9:11]
    async with sm() as s:
        story_of = dict(
            (await s.execute(select(StoryArticle.article_id, StoryArticle.story_id))).all()
        )
        assert len({story_of[i] for i in e1}) == 1
        assert len({story_of[i] for i in e2}) == 1
        assert len({story_of[i] for i in ids[:6]}) == 6  # fillers stay single
        s1 = await s.get(Story, story_of[e1[0]])
        assert (s1.article_count, s1.source_count) == (3, 2)  # editions count once
        methods = (
            (await s.execute(select(StoryArticle.method).where(StoryArticle.story_id == s1.id)))
            .scalars()
            .all()
        )
        assert sorted(methods) == ["seed", "similarity", "similarity"]
        labels = set((await s.execute(select(ArticleClusterVector.model))).scalars())
        assert labels == {vector_label(emb)}


async def test_clustering_is_incremental(clustered):
    sm, emb, ids, _ = clustered
    async with sm() as s:
        story_id = await s.scalar(
            select(StoryArticle.story_id).where(StoryArticle.article_id == ids[6])
        )
        before = await s.scalar(select(Story.member_fingerprint).where(Story.id == story_id))
    calls = emb.calls
    [late] = await _add_articles(sm, [("forbes_ge", "ქედის ტრაგედიის დეტალები E1", "ka", 2)])
    stats = await cluster_new_articles(sm, emb, PARAMS, center_min_vectors=3)
    assert stats["clustered"] == 1 and stats["joined"] == 1
    assert emb.calls == calls + 1  # stored vectors are not embedded again
    async with sm() as s:
        assert (
            await s.scalar(select(StoryArticle.story_id).where(StoryArticle.article_id == late))
            == story_id
        )
        story = await s.get(Story, story_id)
        assert (story.article_count, story.source_count) == (4, 3)
        assert story.member_fingerprint != before
    assert (await cluster_new_articles(sm, emb, PARAMS))["clustered"] == 0


async def test_clustering_waits_for_enough_reference_vectors(seeded):
    emb = EventEmbedder()
    await _add_articles(seeded, [("bm_ge", "ერთი სტატია E1", "ka", 1)])
    stats = await cluster_new_articles(seeded, emb, PARAMS, center_min_vectors=50)
    assert stats["deferred"] == 1 and stats["clustered"] == 0
    async with seeded() as s:
        assert await s.scalar(select(func.count()).select_from(StoryArticle)) == 0
        assert await s.scalar(select(func.count()).select_from(ArticleClusterVector)) == 1


@pytest.fixture
async def client(clustered):
    from app.core.security import limiter
    from app.main import create_app

    app = create_app()
    app.state.llm = None
    limiter.reset()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


async def _story_id(sm, article_id):
    async with sm() as s:
        return await s.scalar(
            select(StoryArticle.story_id).where(StoryArticle.article_id == article_id)
        )


async def test_story_list_filters_and_sorting(client, clustered):
    sm, _, ids, _ = clustered
    s1, s2 = await _story_id(sm, ids[6]), await _story_id(sm, ids[9])

    r = await client.get("/api/v1/stories")
    assert r.status_code == 200
    body = r.json()
    assert [i["id"] for i in body["items"]] == [s1]  # multi-source only by default
    item = body["items"][0]
    assert item["source_count"] == 2 and item["article_count"] == 3
    assert {p["publisher"] for p in item["publishers"]} == {"bm.ge", "interpressnews.ge"}
    assert item["status"] == "developing" and item["ai"] is None

    r = await client.get("/api/v1/stories", params={"multi_source": "false", "sort": "coverage"})
    assert [i["id"] for i in r.json()["items"]] == [s1, s2]  # singletons never listed

    r = await client.get("/api/v1/stories", params={"multi_source": "false", "page_size": 1})
    assert r.json()["total"] == 2 and len(r.json()["items"]) == 1

    r = await client.get("/api/v1/stories", params={"q": "ქედა"})
    assert [i["id"] for i in r.json()["items"]] == [s1]

    r = await client.get("/api/v1/stories", params={"status": "ended"})
    assert r.json()["items"] == []

    assert (await client.get("/api/v1/stories", params={"sort": "nope"})).status_code == 422


async def test_story_detail_timeline_articles_and_refs(client, clustered):
    sm, _, ids, _ = clustered
    s1 = await _story_id(sm, ids[6])

    r = await client.get(f"/api/v1/stories/{s1}")
    assert r.status_code == 200 and r.json()["article_count"] == 3

    r = await client.get(f"/api/v1/stories/{s1}/timeline")
    entries = r.json()["entries"]
    assert [e["article_id"] for e in entries] == ids[6:9]  # oldest first
    assert [e["published_at"] for e in entries] == sorted(e["published_at"] for e in entries)
    assert sum(d["count"] for d in r.json()["per_day"]) == 3

    r = await client.get(f"/api/v1/stories/{s1}/articles")
    assert [a["id"] for a in r.json()] == ids[8:5:-1]  # newest first

    r = await client.get(f"/api/v1/articles/{ids[6]}")
    assert r.json()["story"] == {"id": s1, "article_count": 3, "source_count": 2}
    r = await client.get(f"/api/v1/articles/{ids[0]}")
    assert r.json()["story"] is None  # single-article stories are not exposed

    r = await client.get("/api/v1/dashboard")
    s2 = await _story_id(sm, ids[9])
    # trend = articles_24h * (1 + 0.5 * (publishers_24h - 1)): 3 * 1.5 beats 2 * 1
    assert [t["id"] for t in r.json()["trending_stories"]] == [s1, s2]

    for path in ("", "/timeline", "/articles", "/analysis"):
        assert (await client.get(f"/api/v1/stories/999999{path}")).status_code == 404


async def test_story_analysis_resolves_citations(client, clustered):
    sm, _, ids, _ = clustered
    s1 = await _story_id(sm, ids[6])
    assert (await client.get(f"/api/v1/stories/{s1}/analysis")).status_code == 404
    async with sm() as s:
        story = await s.get(Story, s1)
        s.add(
            StoryAnalysis(
                story_id=s1,
                member_fingerprint=story.member_fingerprint,
                status="completed",
                attempts=1,
                article_count=3,
                model_version="qwen-test",
                prompt_version="story-v1",
                payload={
                    "ka": {"title": "ქედის ინციდენტი", "overview": "სახურავი ჩაინგრა [1][3]."}
                },
                sources=[
                    {"n": 1, "article_id": ids[6], "publisher": "bm.ge"},
                    {"n": 3, "article_id": ids[8], "publisher": "interpressnews.ge"},
                ],
                checks={"ka": {"dropped": {"unsupported_number": 2}, "removed": [], "claims": 5}},
            )
        )
        await s.commit()
    r = await client.get(f"/api/v1/stories/{s1}/analysis")
    assert r.status_code == 200
    body = r.json()
    assert body["method"] == "llm" and body["model_version"] == "qwen-test"
    assert body["languages"] == ["ka"] and body["claims_dropped"] == 2
    assert [(c["n"], c["article_id"]) for c in body["sources"]] == [(1, ids[6]), (3, ids[8])]
    listed = (await client.get("/api/v1/stories")).json()["items"][0]
    assert listed["ai"]["title"] == {"ka": "ქედის ინციდენტი"}


async def test_read_only_role_can_select_story_tables(seeded):
    async with seeded() as s:
        role = await s.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = 'newspulse_ro'"))
        if not role:
            pytest.skip("newspulse_ro role not present in this database")
        for table in ("stories", "story_articles", "story_analyses", "article_cluster_vectors"):
            assert await s.scalar(
                text("SELECT has_table_privilege('newspulse_ro', :t, 'SELECT')"), {"t": table}
            )
            assert not await s.scalar(
                text("SELECT has_table_privilege('newspulse_ro', :t, 'INSERT')"), {"t": table}
            )


class TrackingSessions:
    """Wraps a sessionmaker and counts sessions that are open right now."""

    def __init__(self, sm) -> None:
        self.sm = sm
        self.open = 0

    def __call__(self):
        @asynccontextmanager
        async def session():
            self.open += 1
            try:
                async with self.sm() as s:
                    yield s
            finally:
                self.open -= 1

        return session()


class NoSessionDuringGenerationLLM:
    model_name = "fake-llm"

    def __init__(self, sessions: TrackingSessions) -> None:
        self.sessions = sessions
        self.calls = 0

    async def complete_json(self, messages, schema, max_tokens=400, temperature=0.2):
        # Neon closes idle connections; a session held across a long generation made
        # every story analysis fail in production with "connection is closed".
        assert self.sessions.open == 0, "a database session is open during generation"
        self.calls += 1
        out = {
            "title": "ქედაში მაღაზიის სახურავი ჩაინგრა",
            "overview": "ქედაში მაღაზიის სახურავი ჩაინგრა [1, 2].",
            "key_developments": ["მაღაზიის სახურავი ჩაინგრა [2]."],
            "main_topics": ["ქედა"],
        }
        return LLMResponse(content=json.dumps(out, ensure_ascii=False), latency_ms=1)


async def test_story_analysis_holds_no_connection_while_the_model_writes(clustered):
    sm, _, ids, _ = clustered
    sessions = TrackingSessions(sm)
    llm = NoSessionDuringGenerationLLM(sessions)
    outcome = await analyse_stories(sessions, llm)
    assert outcome == {"completed": 1, "failed": 0, "unchanged": 0}
    assert llm.calls == 2  # Georgian and English
    async with sm() as s:
        row = (await s.scalars(select(StoryAnalysis))).one()
        assert row.story_id == await _story_id(sm, ids[6]) and row.status == "completed"
        assert set(row.payload) == {"ka", "en"}
