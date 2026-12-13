"""Response/request models for the public REST API (also drive the OpenAPI docs)."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Page[T](BaseModel):
    items: list[T]
    total: int
    page: int
    page_size: int
    pages: int


class ErrorBody(BaseModel):
    code: str
    message: str
    details: list[dict] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class SourceRef(BaseModel):
    slug: str
    name: str


class AnalysisOut(BaseModel):
    summary: str | None
    summary_method: Literal["llm", "extractive", "none"]
    category: str
    category_method: str
    sentiment: str | None
    keywords: list[str]
    model_version: str
    processed_at: datetime


class StoryRef(BaseModel):
    """The story an article belongs to (only stories with 2+ articles)."""

    id: int
    article_count: int
    source_count: int


class ArticleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    url: str
    source: SourceRef
    language: str
    original_category: str | None
    published_at: datetime
    collected_at: datetime
    excerpt: str | None = Field(
        description="Publisher excerpt; only present where the source's terms permit it."
    )
    processing_status: str
    analysis: AnalysisOut | None
    matched_keywords: list[str] = []
    relevance: float | None = None
    story: StoryRef | None = None


class RelatedArticle(BaseModel):
    id: int
    title: str
    url: str
    source: SourceRef
    published_at: datetime
    similarity: float


class ArticleDetail(ArticleOut):
    related: list[RelatedArticle] = []


class SourceOut(BaseModel):
    slug: str
    name: str
    homepage_url: str
    feed_url: str
    method: str
    language: str
    enabled: bool
    display_excerpt: bool
    terms_url: str | None
    terms_note: str | None
    article_count: int
    articles_last_7d: int
    last_article_at: datetime | None
    last_collected_at: datetime | None
    last_run_status: str | None
    status: Literal["operational", "degraded", "failing", "disabled", "pending"]


class KeywordOut(BaseModel):
    slug: str
    term: str
    group: str
    aliases: list[str]
    total_mentions: int
    article_count: int
    mentions_7d: int
    mentions_prev_7d: int
    trend_pct: float | None


class DailyCount(BaseModel):
    day: date
    count: int


class RelatedKeyword(BaseModel):
    term: str
    count: int
    kind: Literal["monitored", "ai_extracted"]


class KeywordDetail(KeywordOut):
    history: list[DailyCount]
    related: list[RelatedKeyword]
    articles: list[ArticleOut]


class WatchTermOut(BaseModel):
    term: str
    article_count: int
    history: list[DailyCount]
    latest: list[ArticleOut]


class NameCount(BaseModel):
    name: str
    count: int


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    job_type: str
    trigger: str
    status: str
    started_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    articles_discovered: int
    articles_inserted: int
    duplicates_skipped: int
    analyses_completed: int
    analyses_failed: int
    error_count: int
    ai_status: str | None
    details: dict
    message: str | None


class RunErrorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    source_slug: str | None
    stage: str
    error_type: str
    message: str
    url: str | None
    created_at: datetime


class RunDetail(RunOut):
    errors: list[RunErrorOut]


class DashboardOut(BaseModel):
    total_articles: int
    articles_today: int
    active_sources: int
    total_sources: int
    monitored_keywords: int
    analyzed_articles: int
    collection_success_rate: float | None
    coverage: list[DailyCount]
    top_sources: list[NameCount]
    trending_keywords: list[KeywordOut]
    sentiment: list[NameCount]
    categories: list[NameCount]
    recent_articles: list[ArticleOut]
    latest_run: RunOut | None
    trending_stories: list["StoryListItem"] = []


class SeriesPoint(BaseModel):
    day: date
    values: dict[str, int]


class AnalyticsOut(BaseModel):
    days: int
    total_articles: int
    volume: list[DailyCount]
    volume_by_source: list[SeriesPoint]
    sources: list[NameCount]
    categories: list[NameCount]
    languages: list[NameCount]
    sentiment: list[NameCount]
    sentiment_by_category: list[dict]
    keyword_trends: list[SeriesPoint]
    top_keywords: list[NameCount]
    top_ai_keywords: list[NameCount]
    processing: list[NameCount]


class ReportListItem(BaseModel):
    id: int
    report_date: date
    generated_at: datetime
    article_count: int
    summary_method: str
    headline: str | None


class ReportOut(BaseModel):
    id: int
    report_date: date
    generated_at: datetime
    article_count: int
    summary: str | None
    summary_method: str
    model_version: str | None
    payload: dict


class Citation(BaseModel):
    index: int
    article_id: int
    title: str
    source: str
    url: str
    published_at: datetime
    summary: str | None
    summary_method: str | None


class AISearchRequest(BaseModel):
    question: str = Field(min_length=3, max_length=300)
    days: int = Field(default=30, ge=1, le=90)


class AISearchResponse(BaseModel):
    mode: Literal["generative", "extractive", "insufficient"]
    question: str
    answer: str | None = Field(description="Only present in generative mode.")
    model: str | None
    generated_at: datetime
    note: str
    citations: list[Citation]
    interpreted_terms: list[str]
    date_from: datetime | None


class BriefingOut(BaseModel):
    question_key: str
    question: str
    answer: str | None
    mode: str
    model_version: str | None
    generated_at: datetime
    window_start: datetime
    window_end: datetime
    citations: list[dict]


class HealthOut(BaseModel):
    status: Literal["ok"]
    version: str
    environment: str


# ---------------------------------------------------------------- stories


class StoryPublisher(BaseModel):
    publisher: str
    name: str
    article_count: int


class StoryAIPreview(BaseModel):
    """Title and overview per language from the latest grounded AI analysis."""

    title: dict[str, str]
    overview: dict[str, str]
    model_version: str | None
    generated_at: datetime


class StoryListItem(BaseModel):
    id: int
    headline: str = Field(description="Rule-chosen headline: the member closest to the centroid")
    representative_article_id: int | None
    category: str | None
    status: Literal["developing", "stable", "ended"]
    article_count: int
    source_count: int = Field(description="Distinct publishers; editions of one outlet count once")
    publishers: list[StoryPublisher]
    first_published_at: datetime
    last_published_at: datetime
    articles_24h: int
    trend_score: float
    activity: list[DailyCount]
    ai: StoryAIPreview | None = None


class StoryTimelineEntry(BaseModel):
    article_id: int
    title: str
    url: str
    source: SourceRef
    publisher: str
    publisher_name: str
    language: str
    published_at: datetime
    similarity: float
    method: str


class StoryTimeline(BaseModel):
    story_id: int
    entries: list[StoryTimelineEntry]
    per_day: list[DailyCount]
    publishers: list[StoryPublisher]


class StoryCitation(BaseModel):
    n: int
    article_id: int
    title: str
    url: str
    source: SourceRef
    publisher_name: str
    published_at: datetime


class StoryAnalysisOut(BaseModel):
    story_id: int
    method: Literal["llm"] = "llm"
    model_version: str | None
    generated_at: datetime
    analysed_article_count: int
    current_article_count: int
    languages: list[str]
    content: dict[str, dict] = Field(
        description="Per language: title, overview, key_developments, main_topics, key_facts, "
        "coverage_differences, conflicts, uncertain, latest_development. [n] markers cite "
        "`sources`."
    )
    sources: list[StoryCitation]
    claims_dropped: int = Field(description="Generated claims removed by the grounding checks")


# Forward reference: DashboardOut lists stories defined further down.
DashboardOut.model_rebuild()
