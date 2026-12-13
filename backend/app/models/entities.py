"""ORM entities.

SQLAlchemy 2.0 "typed" declarative style: `Mapped[int]` annotations give the column
type to both SQLAlchemy and static type checkers. `Mapped[str | None]` means nullable.
"""

import enum
from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    ARRAY,
    Boolean,
    Computed,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

EMBEDDING_DIM = 384


class ProcessingStatus(enum.StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class RunStatus(enum.StrEnum):
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"  # some collectors / items failed, others succeeded
    FAILED = "failed"
    SKIPPED = "skipped"


def _enum(cls: type[enum.Enum], name: str) -> Enum:
    # Store the enum *values* ("pending") rather than member names ("PENDING").
    return Enum(cls, name=name, values_callable=lambda e: [m.value for m in e])


class Source(TimestampMixin, Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    homepage_url: Mapped[str] = mapped_column(String(512))
    feed_url: Mapped[str] = mapped_column(String(512))
    method: Mapped[str] = mapped_column(String(16))  # rss | html
    language: Mapped[str] = mapped_column(String(8))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Whether the source's terms allow showing the publisher excerpt in our UI.
    display_excerpt: Mapped[bool] = mapped_column(Boolean, default=False)
    terms_url: Mapped[str | None] = mapped_column(String(512))
    terms_note: Mapped[str | None] = mapped_column(Text)
    # Publisher identity across editions (seeded from the registry). Nullable for
    # expand/contract: the deployed API does not read it yet.
    publisher: Mapped[str | None] = mapped_column(String(64))
    publisher_name: Mapped[str | None] = mapped_column(String(128))

    articles: Mapped[list["Article"]] = relationship(back_populates="source")


class Article(TimestampMixin, Base):
    __tablename__ = "articles"
    __table_args__ = (
        Index("ix_articles_published_at", "published_at"),
        Index("ix_articles_source_published", "source_id", "published_at"),
        Index("ix_articles_processing", "processing_status", "processing_started_at"),
        Index("ix_articles_search_vector", "search_vector", postgresql_using="gin"),
        Index(
            "ix_articles_title_trgm",
            "title",
            postgresql_using="gin",
            postgresql_ops={"title": "gin_trgm_ops"},
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("sources.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(Text)
    url: Mapped[str] = mapped_column(Text)
    canonical_url: Mapped[str] = mapped_column(Text, unique=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True)
    excerpt: Mapped[str | None] = mapped_column(String(320))
    language: Mapped[str] = mapped_column(String(8))
    original_category: Mapped[str | None] = mapped_column(String(128))
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    processing_status: Mapped[ProcessingStatus] = mapped_column(
        _enum(ProcessingStatus, "processing_status"), default=ProcessingStatus.PENDING
    )
    processing_attempts: Mapped[int] = mapped_column(Integer, default=0)
    processing_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processing_error: Mapped[str | None] = mapped_column(Text)

    # Generated column: Postgres keeps it in sync automatically. 'simple' config because
    # Postgres ships no Georgian stemmer; it lowercases and splits on word boundaries.
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            "to_tsvector('simple', coalesce(title, '') || ' ' || coalesce(excerpt, ''))",
            persisted=True,
        ),
    )

    source: Mapped[Source] = relationship(back_populates="articles")
    analyses: Mapped[list["ArticleAnalysis"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )
    keyword_matches: Mapped[list["ArticleKeywordMatch"]] = relationship(
        back_populates="article", cascade="all, delete-orphan"
    )


class ArticleAnalysis(TimestampMixin, Base):
    __tablename__ = "article_analyses"
    __table_args__ = (
        UniqueConstraint("article_id", "model_version"),
        Index("ix_article_analyses_search_vector", "search_vector", postgresql_using="gin"),
        Index("ix_article_analyses_category", "category"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"))
    summary: Mapped[str | None] = mapped_column(Text)
    summary_method: Mapped[str] = mapped_column(String(16))  # llm | extractive | none
    category: Mapped[str] = mapped_column(String(32))
    category_confidence: Mapped[float | None] = mapped_column(Float)
    category_method: Mapped[str] = mapped_column(String(16))  # embedding | llm | source
    sentiment: Mapped[str | None] = mapped_column(String(16))  # positive | neutral | negative
    sentiment_method: Mapped[str | None] = mapped_column(String(16))
    keywords: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    language: Mapped[str] = mapped_column(String(8))
    input_scope: Mapped[str] = mapped_column(String(16))  # lead | excerpt | title
    model_version: Mapped[str] = mapped_column(String(160))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR,
        Computed(
            # np_text_array_join: IMMUTABLE wrapper created in the first migration
            # (array_to_string itself is STABLE, which generated columns reject).
            "to_tsvector('simple', coalesce(summary, '') || ' ' || "
            "coalesce(np_text_array_join(keywords), ''))",
            persisted=True,
        ),
    )

    article: Mapped[Article] = relationship(back_populates="analyses")


class MonitoringKeyword(TimestampMixin, Base):
    __tablename__ = "monitoring_keywords"

    id: Mapped[int] = mapped_column(primary_key=True)
    term: Mapped[str] = mapped_column(String(128))
    slug: Mapped[str] = mapped_column(String(128), unique=True)
    group: Mapped[str] = mapped_column(String(32))  # industry | brand | topic
    # Alternative spellings / translations, e.g. ["AI", "ხელოვნური ინტელექტი"]
    aliases: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    matches: Mapped[list["ArticleKeywordMatch"]] = relationship(back_populates="keyword")


class ArticleKeywordMatch(Base):
    __tablename__ = "article_keyword_matches"
    __table_args__ = (Index("ix_article_keyword_matches_keyword", "keyword_id"),)

    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True
    )
    keyword_id: Mapped[int] = mapped_column(
        ForeignKey("monitoring_keywords.id", ondelete="CASCADE"), primary_key=True
    )
    mention_count: Mapped[int] = mapped_column(Integer)
    in_title: Mapped[bool] = mapped_column(Boolean, default=False)
    relevance: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(16), default="rule")
    matched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    article: Mapped[Article] = relationship(back_populates="keyword_matches")
    keyword: Mapped[MonitoringKeyword] = relationship(back_populates="matches")


class CollectionRun(Base):
    __tablename__ = "collection_runs"
    __table_args__ = (Index("ix_collection_runs_started_at", "started_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    job_type: Mapped[str] = mapped_column(String(16))  # pipeline | collect | process | report
    trigger: Mapped[str] = mapped_column(String(16))  # schedule | manual | local | admin
    status: Mapped[RunStatus] = mapped_column(_enum(RunStatus, "run_status"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    articles_discovered: Mapped[int] = mapped_column(Integer, default=0)
    articles_inserted: Mapped[int] = mapped_column(Integer, default=0)
    duplicates_skipped: Mapped[int] = mapped_column(Integer, default=0)
    analyses_completed: Mapped[int] = mapped_column(Integer, default=0)
    analyses_failed: Mapped[int] = mapped_column(Integer, default=0)
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    ai_status: Mapped[str | None] = mapped_column(String(32))
    # Per-source breakdown: {"bm_ge": {"discovered": 20, "inserted": 3, ...}}
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    message: Mapped[str | None] = mapped_column(Text)

    errors: Mapped[list["CollectionError"]] = relationship(
        back_populates="run", cascade="all, delete-orphan"
    )


class CollectionError(Base):
    __tablename__ = "collection_errors"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(
        ForeignKey("collection_runs.id", ondelete="CASCADE"), index=True
    )
    source_slug: Mapped[str | None] = mapped_column(String(64))
    stage: Mapped[str] = mapped_column(String(32))  # discover | detail | insert | analyze
    error_type: Mapped[str] = mapped_column(String(128))
    message: Mapped[str] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    run: Mapped[CollectionRun] = relationship(back_populates="errors")


class DailyReport(Base):
    __tablename__ = "daily_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_date: Mapped[date] = mapped_column(Date, unique=True)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    article_count: Mapped[int] = mapped_column(Integer)
    summary: Mapped[str | None] = mapped_column(Text)
    summary_method: Mapped[str] = mapped_column(String(16))  # llm | none
    model_version: Mapped[str | None] = mapped_column(String(160))
    payload: Mapped[dict] = mapped_column(JSONB)


class PreparedAnswer(Base):
    """Pre-generated RAG briefings for suggested questions (generated in CI by the local LLM)."""

    __tablename__ = "prepared_answers"

    id: Mapped[int] = mapped_column(primary_key=True)
    question_key: Mapped[str] = mapped_column(String(64), unique=True)
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(16))  # generative | insufficient
    citations: Mapped[list] = mapped_column(JSONB, default=list)
    model_version: Mapped[str | None] = mapped_column(String(160))
    window_start: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    window_end: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class ArticleClusterVector(Base):
    """Embedding of title + stored excerpt, used only for story clustering.

    Separate from `article_analyses.embedding`, which exists only after the LLM step
    and was computed from in-memory lead text that cannot be reproduced later.
    """

    __tablename__ = "article_cluster_vectors"

    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True
    )
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    model: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Story(TimestampMixin, Base):
    """Articles from one or more publishers about the same real-world event.

    Grouping is rule-based on embeddings (see app/services/stories.py), not generative.
    """

    __tablename__ = "stories"
    __table_args__ = (
        Index("ix_stories_last_published_at", "last_published_at"),
        Index("ix_stories_coverage", "source_count", "last_published_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    first_published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    article_count: Mapped[int] = mapped_column(Integer, default=1)
    # Distinct publishers (not editions): Interpressnews KA + EN count once.
    source_count: Mapped[int] = mapped_column(Integer, default=1)
    # Normalised mean of the member vectors, recomputed from members on every change.
    centroid: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    # The seed article's vector. New members must also stay close to it, which stops
    # the centroid drifting away from the original event through a chain of members.
    anchor: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIM))
    representative_article_id: Mapped[int | None] = mapped_column(
        ForeignKey("articles.id", ondelete="SET NULL")
    )
    category: Mapped[str | None] = mapped_column(String(32))
    member_fingerprint: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    members: Mapped[list["StoryArticle"]] = relationship(
        back_populates="story", cascade="all, delete-orphan"
    )


class StoryArticle(Base):
    __tablename__ = "story_articles"
    __table_args__ = (Index("ix_story_articles_story_id", "story_id"),)

    # Primary key on article_id: an article belongs to at most one story.
    article_id: Mapped[int] = mapped_column(
        ForeignKey("articles.id", ondelete="CASCADE"), primary_key=True
    )
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    similarity: Mapped[float] = mapped_column(Float)  # cosine to the centroid at assignment
    anchor_similarity: Mapped[float] = mapped_column(Float)
    lexical_overlap: Mapped[float] = mapped_column(Float)
    score: Mapped[float] = mapped_column(Float)
    method: Mapped[str] = mapped_column(String(16), default="similarity")  # similarity | seed
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    story: Mapped[Story] = relationship(back_populates="members")


class StoryAnalysis(Base):
    """LLM analysis of one story, for one exact set of member articles."""

    __tablename__ = "story_analyses"
    __table_args__ = (
        UniqueConstraint("story_id", "member_fingerprint"),
        Index("ix_story_analyses_story_generated", "story_id", "generated_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    story_id: Mapped[int] = mapped_column(ForeignKey("stories.id", ondelete="CASCADE"))
    member_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(16))  # completed | failed
    attempts: Mapped[int] = mapped_column(Integer, default=1)
    article_count: Mapped[int] = mapped_column(Integer)
    model_version: Mapped[str | None] = mapped_column(String(160))
    prompt_version: Mapped[str | None] = mapped_column(String(32))
    # {"en": {...StoryAnalysisOutput}, "ka": {...}}; citation numbers refer to `sources`.
    payload: Mapped[dict] = mapped_column(JSONB, default=dict)
    # [{"n": 1, "article_id": 42}, ...]: stable mapping of citation numbers to articles.
    sources: Mapped[list] = mapped_column(JSONB, default=list)
    # Grounding checks applied before storing (items dropped, reasons).
    checks: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
