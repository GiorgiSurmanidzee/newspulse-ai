"""Story Intelligence: group articles about the same real-world event.

Rule-based on embeddings, not generative (labelled that way in the UI):

    score = cos(article, story centroid)
            + lexical_weight * best title-stem overlap with a member
            - time_weight * hours outside the story's time span / window

An article joins the best-scoring story when
  - the score reaches `threshold`,
  - cosine to the centroid reaches `cos_floor` (shared words alone never match),
  - cosine to the story's *anchor* (its seed article) reaches `anchor_floor`, and
  - it falls inside the activity window and the story's maximum time span.
Otherwise it seeds a new story. The anchor and span checks stop drift: without
them a chain of slightly-different articles can walk a centroid from one event to
another (A~B, B~C, but A!~C).

`StoryClusterer` is pure and in-memory, so the scheduled job and the evaluation in
`eval/stories` run exactly the same algorithm.
"""

import hashlib
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Protocol

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.core.logging import get_logger
from app.models import (
    Article,
    ArticleClusterVector,
    Source,
    Story,
    StoryArticle,
)
from app.repositories.articles import latest_analysis_subquery
from app.services.story_rules import story_status, trend_score  # noqa: F401 (re-export)

log = get_logger(__name__)


class StoryEmbedder(Protocol):
    model_name: str

    def embed_queries(self, texts: list[str]) -> list[list[float]]: ...


# ---------------------------------------------------------------- lexical overlap

_TOKEN = re.compile(r"\w+", re.UNICODE)
STEM_CHARS = 5  # Georgian case endings: ქედაში / ქედის / ქედა -> "ქედა"/"ქედაშ"; see below
_STOPWORDS = frozenset(
    {
        # English
        "the", "and", "for", "with", "that", "this", "from", "have", "has", "will", "was",
        "were", "are", "about", "after", "over", "into", "their", "they", "said", "says",
        "georgia", "georgian", "tbilisi",
        # Georgian function words and newsroom boilerplate
        "შედეგად", "მიერ", "შესახებ", "თუმცა", "ასევე", "რომელიც", "რომ", "ამის", "უნდა",
        "არის", "იყო", "განაცხადა", "აცხადებს", "საქართველოს", "საქართველოში", "მედია",
        "თბილისში", "ინფორმაციით",
    }
)  # fmt: skip


# Georgian -> Latin (national romanisation), then a fold of digraphs and spelling
# variants, so a name written in either script gives the same stem:
# პაპუაშვილი / Papuashvili -> "papua", კობახიძე / Kobakhidze -> "kobak".
_KA_LATIN = str.maketrans(
    {
        "ა": "a", "ბ": "b", "გ": "g", "დ": "d", "ე": "e", "ვ": "v", "ზ": "z", "თ": "t",
        "ი": "i", "კ": "k", "ლ": "l", "მ": "m", "ნ": "n", "ო": "o", "პ": "p", "ჟ": "zh",
        "რ": "r", "ს": "s", "ტ": "t", "უ": "u", "ფ": "p", "ქ": "k", "ღ": "gh", "ყ": "q",
        "შ": "sh", "ჩ": "ch", "ც": "ts", "ძ": "dz", "წ": "ts", "ჭ": "ch", "ხ": "kh",
        "ჯ": "j", "ჰ": "h",
    }
)  # fmt: skip
_FOLD = (("kh", "k"), ("gh", "g"), ("sh", "s"), ("ch", "c"), ("zh", "z"), ("ts", "c"),
         ("dz", "z"), ("q", "k"), ("w", "v"), ("y", "i"))  # fmt: skip


def _latin(token: str) -> str:
    token = token.translate(_KA_LATIN)
    for a, b in _FOLD:
        token = token.replace(a, b)
    return token


def title_stems(title: str) -> frozenset[str]:
    """Word prefixes of a title, for a cheap overlap that works across both scripts.

    Georgian inflects by suffix (ქედა, ქედაში, ქედის), so comparing the first
    STEM_CHARS characters of words of 4+ letters matches most forms of a name. Words
    are romanised first, so names also match between the Georgian and English
    editions. Digits are kept whole: numbers ("1600", "2026") are strong event signals
    in any language.
    """
    stems: set[str] = set()
    for token in _TOKEN.findall(title.lower()):
        if token.isdigit():
            if len(token) >= 2:
                stems.add(token)
        elif len(token) >= 4 and token not in _STOPWORDS:
            stems.add(_latin(token)[:STEM_CHARS])
    return frozenset(stems)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# ---------------------------------------------------------------- pure clustering


@dataclass(frozen=True, slots=True)
class ClusterParams:
    # Chosen on the tune split of eval/stories (centred e5 vectors): see docs.
    threshold: float = 0.375
    cos_floor: float = 0.30
    anchor_floor: float = 0.20
    lexical_weight: float = 0.0
    time_weight: float = 0.10
    window_hours: float = 72.0
    max_span_hours: float = 168.0

    @classmethod
    def from_settings(cls, s: Settings) -> "ClusterParams":
        return cls(
            threshold=s.story_threshold,
            cos_floor=s.story_cos_floor,
            anchor_floor=s.story_anchor_floor,
            lexical_weight=s.story_lexical_weight,
            time_weight=s.story_time_weight,
            window_hours=s.story_window_hours,
            max_span_hours=s.story_max_span_hours,
        )


@dataclass(slots=True)
class Item:
    """One article as the clusterer sees it."""

    article_id: int
    vector: np.ndarray  # L2-normalised
    stems: frozenset[str]
    publisher: str
    published_at: datetime


@dataclass(slots=True)
class Match:
    cos: float
    anchor_cos: float
    lexical: float
    hours_outside: float
    score: float


@dataclass(slots=True)
class StoryState:
    story_id: int | None  # None until persisted
    anchor: np.ndarray
    members: list[Item] = field(default_factory=list)
    centroid: np.ndarray | None = None
    first: datetime | None = None
    last: datetime | None = None
    touched: bool = False

    def add(self, item: Item) -> None:
        self.members.append(item)
        self.centroid = _normalise(np.mean([m.vector for m in self.members], axis=0))
        self.first = min(self.first or item.published_at, item.published_at)
        self.last = max(self.last or item.published_at, item.published_at)
        self.touched = True

    @property
    def publishers(self) -> set[str]:
        return {m.publisher for m in self.members}


def _normalise(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n else v


def hours_outside(published_at: datetime, first: datetime, last: datetime) -> float:
    """0 inside the story's span, else hours before its first / after its last article."""
    if published_at < first:
        return (first - published_at).total_seconds() / 3600
    if published_at > last:
        return (published_at - last).total_seconds() / 3600
    return 0.0


def score_match(item: Item, story: StoryState, p: ClusterParams) -> Match | None:
    """Score an article against one story; None when a hard rule excludes it."""
    assert story.centroid is not None and story.first and story.last
    gap = hours_outside(item.published_at, story.first, story.last)
    if gap > p.window_hours:
        return None  # outdated: the story was quiet for too long, or not yet started
    span = max(story.last, item.published_at) - min(story.first, item.published_at)
    if span > timedelta(hours=p.max_span_hours):
        return None
    cos = float(item.vector @ story.centroid)
    anchor_cos = float(item.vector @ story.anchor)
    # Best overlap with the most recent members (bounded work on long stories).
    lexical = max((jaccard(item.stems, m.stems) for m in story.members[-20:]), default=0.0)
    score = cos + p.lexical_weight * lexical - p.time_weight * gap / p.window_hours
    return Match(cos, anchor_cos, lexical, gap, score)


def accepts(m: Match, p: ClusterParams) -> bool:
    return m.score >= p.threshold and m.cos >= p.cos_floor and m.anchor_cos >= p.anchor_floor


class StoryClusterer:
    """Online (incremental) clustering over a set of currently open stories."""

    def __init__(self, params: ClusterParams, stories: Iterable[StoryState] = ()) -> None:
        self.params = params
        self.stories: list[StoryState] = list(stories)

    def add(self, item: Item) -> tuple[StoryState, Match | None]:
        best: tuple[StoryState, Match] | None = None
        for story in self.stories:
            m = score_match(item, story, self.params)
            if m and accepts(m, self.params) and (best is None or m.score > best[1].score):
                best = (story, m)
        if best:
            best[0].add(item)
            return best
        story = StoryState(story_id=None, anchor=item.vector)
        story.add(item)
        self.stories.append(story)
        return story, None


@dataclass(frozen=True, slots=True)
class Centering:
    """Per-language mean vectors subtracted before any cosine.

    Sentence embeddings of one language share a large common component (every
    Georgian headline looks alike to the model), which compresses cosines and blurs
    events together; English and Georgian also sit in different regions. Removing
    each language's mean, estimated from recent articles without any labels, spreads
    the scores and aligns the two languages (see docs/ai-evaluation.md).
    """

    means: dict[str, np.ndarray]
    pooled: np.ndarray

    @classmethod
    def fit(cls, vectors: Iterable[tuple[str, np.ndarray]], min_vectors: int) -> "Centering | None":
        """None when there are too few vectors overall to estimate a mean; a language
        with fewer than `min_vectors` falls back to the mean over all languages."""
        by_lang: dict[str, list[np.ndarray]] = {}
        for lang, v in vectors:
            by_lang.setdefault(lang, []).append(v)
        everything = [v for vs in by_lang.values() for v in vs]
        if len(everything) < min_vectors:
            return None
        means = {
            lang: np.mean(vs, axis=0) for lang, vs in by_lang.items() if len(vs) >= min_vectors
        }
        return cls(means=means, pooled=np.mean(everything, axis=0))

    def apply(self, vector: np.ndarray, language: str) -> np.ndarray:
        return _normalise(vector - self.means.get(language, self.pooled))


def fingerprint(article_ids: Iterable[int]) -> str:
    return hashlib.sha256(",".join(map(str, sorted(article_ids))).encode()).hexdigest()


def representative(story: StoryState) -> int:
    """Member closest to the centroid (a rule-chosen headline for the story)."""
    assert story.centroid is not None
    return max(story.members, key=lambda m: float(m.vector @ story.centroid)).article_id


def embedding_text(title: str, excerpt: str | None) -> str:
    """Title + publisher excerpt. An excerpt that merely wraps the title in a fixed
    template ("Official statistical release by Geostat: <title>") adds no information
    but makes every release look alike, so it is dropped."""
    excerpt = (excerpt or "").strip()
    if title.strip().lower() in excerpt.lower():
        excerpt = ""
    return f"{title}. {excerpt[:600]}".strip(" .") + "."


# ---------------------------------------------------------------- database job


def vector_label(embedder: StoryEmbedder) -> str:
    """Stored with each vector, so a model change re-embeds instead of mixing spaces."""
    return f"{embedder.model_name}#query"


async def cluster_new_articles(
    sessionmaker: async_sessionmaker[AsyncSession],
    embedder: StoryEmbedder,
    params: ClusterParams,
    batch_size: int = 200,
    center_days: int = 30,
    center_min_vectors: int = 50,
) -> dict[str, int]:
    """Assign up to `batch_size` unclustered articles (oldest first) to stories."""
    label = vector_label(embedder)
    empty = {"clustered": 0, "new_stories": 0, "joined": 0, "embedded": 0, "deferred": 0}
    async with sessionmaker() as session:
        rows = (
            await session.execute(
                select(
                    Article.id,
                    Article.title,
                    Article.excerpt,
                    Article.language,
                    Article.published_at,
                    func.coalesce(Source.publisher, Source.slug).label("publisher"),
                    ArticleClusterVector.embedding,
                )
                .join(Source, Source.id == Article.source_id)
                .outerjoin(
                    ArticleClusterVector,
                    (ArticleClusterVector.article_id == Article.id)
                    & (ArticleClusterVector.model == label),
                )
                .outerjoin(StoryArticle, StoryArticle.article_id == Article.id)
                .where(StoryArticle.article_id.is_(None))
                .order_by(Article.published_at, Article.id)
                .limit(batch_size)
            )
        ).all()
        if not rows:
            return empty

        missing = [r for r in rows if r.embedding is None]
        raw: dict[int, np.ndarray] = {
            r.id: np.asarray(r.embedding, dtype=np.float32) for r in rows if r.embedding is not None
        }
        if missing:
            embedded = embedder.embed_queries([embedding_text(r.title, r.excerpt) for r in missing])
            for r, v in zip(missing, embedded, strict=True):
                raw[r.id] = _normalise(np.asarray(v, dtype=np.float32))
            stmt = insert(ArticleClusterVector).values(
                [
                    {"article_id": r.id, "embedding": raw[r.id].tolist(), "model": label}
                    for r in missing
                ]
            )
            await session.execute(
                stmt.on_conflict_do_update(
                    index_elements=[ArticleClusterVector.article_id],
                    set_={"embedding": stmt.excluded.embedding, "model": stmt.excluded.model},
                )
            )
            await session.flush()

        latest = max(r.published_at for r in rows)
        centering = await reference_centering(
            session, label, latest - timedelta(days=center_days), latest, center_min_vectors
        )
        if centering is None:
            # Too little history to centre the vectors; thresholds assume centred
            # scores, so wait for more articles instead of clustering badly.
            await session.commit()
            log.info("stories.deferred", reason="reference", articles=len(rows))
            return {**empty, "embedded": len(missing), "deferred": len(rows)}

        earliest = min(r.published_at for r in rows)
        open_stories = await _load_open_stories(
            session, earliest - timedelta(hours=params.window_hours), label, centering
        )
        clusterer = StoryClusterer(params, open_stories)
        links: list[dict] = []
        joined = 0
        for r in rows:
            vector = centering.apply(raw[r.id], r.language)
            item = Item(r.id, vector, title_stems(r.title), r.publisher, r.published_at)
            story, match = clusterer.add(item)
            links.append({"story": story, "item": item, "match": match})
            joined += match is not None

        new_stories = [s for s in clusterer.stories if s.story_id is None]
        for s in new_stories:
            obj = Story(
                first_published_at=s.first,
                last_published_at=s.last,
                article_count=len(s.members),
                source_count=len(s.publishers),
                centroid=s.centroid.tolist(),
                anchor=s.anchor.tolist(),
                representative_article_id=representative(s),
                member_fingerprint=fingerprint(m.article_id for m in s.members),
            )
            session.add(obj)
            await session.flush()
            s.story_id = obj.id

        for link in links:
            s, item, m = link["story"], link["item"], link["match"]
            session.add(
                StoryArticle(
                    article_id=item.article_id,
                    story_id=s.story_id,
                    similarity=m.cos if m else 1.0,
                    anchor_similarity=m.anchor_cos if m else 1.0,
                    lexical_overlap=m.lexical if m else 1.0,
                    score=m.score if m else 1.0,
                    method="similarity" if m else "seed",
                )
            )
        touched = [s for s in clusterer.stories if s.touched and s.story_id is not None]
        for s in touched:
            await session.execute(
                Story.__table__.update()
                .where(Story.id == s.story_id)
                .values(
                    first_published_at=s.first,
                    last_published_at=s.last,
                    article_count=len(s.members),
                    source_count=len(s.publishers),
                    centroid=s.centroid.tolist(),
                    anchor=s.anchor.tolist(),
                    representative_article_id=representative(s),
                    member_fingerprint=fingerprint(m.article_id for m in s.members),
                    updated_at=func.now(),
                )
            )
        await session.flush()
        # All open stories, not only touched ones: members analysed after they were
        # clustered (a later run) still update the story's category.
        await refresh_categories(session, [s.story_id for s in clusterer.stories])
        await session.commit()

    stats = {
        "clustered": len(rows),
        "new_stories": len(new_stories),
        "joined": joined,
        "embedded": len(missing),
        "deferred": 0,
    }
    log.info("stories.clustered", **stats)
    return stats


async def reference_centering(
    session: AsyncSession, label: str, since: datetime, until: datetime, min_vectors: int
) -> Centering | None:
    """Per-language means over the stored vectors of articles published in a window."""
    rows = await session.execute(
        select(Article.language, ArticleClusterVector.embedding)
        .join(Article, Article.id == ArticleClusterVector.article_id)
        .where(
            ArticleClusterVector.model == label,
            Article.published_at >= since,
            Article.published_at <= until,
        )
        .order_by(Article.published_at.desc())
        .limit(5000)
    )
    return Centering.fit(((lang, np.asarray(v, dtype=np.float32)) for lang, v in rows), min_vectors)


async def _load_open_stories(
    session: AsyncSession, since: datetime, label: str, centering: Centering
) -> list[StoryState]:
    """Stories that can still receive articles. Centroids and anchors are rebuilt from
    the members' stored vectors, centred with this run's means, so every score of a
    run is computed in one space."""
    story_ids = (
        (await session.execute(select(Story.id).where(Story.last_published_at >= since)))
        .scalars()
        .all()
    )
    if not story_ids:
        return []
    members = await session.execute(
        select(
            StoryArticle.story_id,
            StoryArticle.method,
            Article.id,
            Article.title,
            Article.language,
            Article.published_at,
            func.coalesce(Source.publisher, Source.slug).label("publisher"),
            ArticleClusterVector.embedding,
        )
        .join(Article, Article.id == StoryArticle.article_id)
        .join(Source, Source.id == Article.source_id)
        .join(
            ArticleClusterVector,
            (ArticleClusterVector.article_id == Article.id) & (ArticleClusterVector.model == label),
        )
        .where(StoryArticle.story_id.in_(story_ids))
        .order_by(StoryArticle.story_id, Article.published_at, Article.id)
    )
    grouped: dict[int, list] = {}
    for r in members:
        grouped.setdefault(r.story_id, []).append(r)
    states: list[StoryState] = []
    for story_id, rs in grouped.items():
        items = [
            Item(
                r.id,
                centering.apply(np.asarray(r.embedding, dtype=np.float32), r.language),
                title_stems(r.title),
                r.publisher,
                r.published_at,
            )
            for r in rs
        ]
        seed = next((it for it, r in zip(items, rs, strict=True) if r.method == "seed"), items[0])
        state = StoryState(story_id=story_id, anchor=seed.vector)
        for it in items:
            state.add(it)
        state.touched = False
        states.append(state)
    return states


async def refresh_categories(session: AsyncSession, story_ids: list[int]) -> None:
    """Story category = most common category among members with a finished analysis."""
    if not story_ids:
        return
    la = latest_analysis_subquery()
    rows = await session.execute(
        select(StoryArticle.story_id, la.c.category)
        .join(la, la.c.article_id == StoryArticle.article_id)
        .where(StoryArticle.story_id.in_(story_ids))
    )
    counts: dict[int, Counter[str]] = {}
    for story_id, category in rows:
        if category:
            counts.setdefault(story_id, Counter())[category] += 1
    for story_id, c in counts.items():
        await session.execute(
            Story.__table__.update()
            .where(Story.id == story_id)
            .values(category=c.most_common(1)[0][0])
        )
