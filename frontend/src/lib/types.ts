// Mirrors backend/app/schemas/api.py (the OpenAPI schema at /docs is the contract).

export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
  pages: number
}

export interface SourceRef {
  slug: string
  name: string
}

export type SummaryMethod = 'llm' | 'extractive' | 'none'
export type Sentiment = 'positive' | 'neutral' | 'negative'

export interface Analysis {
  summary: string | null
  summary_method: SummaryMethod
  category: string
  category_method: string
  sentiment: Sentiment | null
  keywords: string[]
  model_version: string
  processed_at: string
}

export interface Article {
  id: number
  title: string
  url: string
  source: SourceRef
  language: string
  original_category: string | null
  published_at: string
  collected_at: string
  excerpt: string | null
  processing_status: string
  analysis: Analysis | null
  matched_keywords: string[]
  relevance: number | null
  /** The story this article belongs to (only stories with 2+ articles). */
  story?: StoryRef | null
}

export interface RelatedArticle {
  id: number
  title: string
  url: string
  source: SourceRef
  published_at: string
  similarity: number
}

export interface ArticleDetail extends Article {
  related: RelatedArticle[]
}

export type SourceStatus = 'operational' | 'degraded' | 'failing' | 'disabled' | 'pending'

export interface Source {
  slug: string
  name: string
  homepage_url: string
  feed_url: string
  method: string
  language: string
  enabled: boolean
  display_excerpt: boolean
  terms_url: string | null
  terms_note: string | null
  article_count: number
  articles_last_7d: number
  last_article_at: string | null
  last_collected_at: string | null
  last_run_status: string | null
  status: SourceStatus
}

export interface Keyword {
  slug: string
  term: string
  group: string
  aliases: string[]
  total_mentions: number
  article_count: number
  mentions_7d: number
  mentions_prev_7d: number
  trend_pct: number | null
}

export interface DailyCount {
  day: string
  count: number
}

export interface RelatedKeyword {
  term: string
  count: number
  kind: 'monitored' | 'ai_extracted'
}

export interface KeywordDetail extends Keyword {
  history: DailyCount[]
  related: RelatedKeyword[]
  articles: Article[]
}

export interface WatchTerm {
  term: string
  article_count: number
  history: DailyCount[]
  latest: Article[]
}

export interface NameCount {
  name: string
  count: number
}

export interface Run {
  id: number
  job_type: string
  trigger: string
  status: 'running' | 'success' | 'partial' | 'failed' | 'skipped'
  started_at: string
  finished_at: string | null
  duration_ms: number | null
  articles_discovered: number
  articles_inserted: number
  duplicates_skipped: number
  analyses_completed: number
  analyses_failed: number
  error_count: number
  ai_status: string | null
  details: Record<string, unknown>
  message: string | null
}

export interface RunError {
  source_slug: string | null
  stage: string
  error_type: string
  message: string
  url: string | null
  created_at: string
}

export interface RunDetail extends Run {
  errors: RunError[]
}

export interface Dashboard {
  total_articles: number
  articles_today: number
  active_sources: number
  total_sources: number
  monitored_keywords: number
  analyzed_articles: number
  collection_success_rate: number | null
  coverage: DailyCount[]
  top_sources: NameCount[]
  trending_keywords: Keyword[]
  sentiment: NameCount[]
  categories: NameCount[]
  recent_articles: Article[]
  latest_run: Run | null
  trending_stories?: StoryListItem[]
}

export interface SeriesPoint {
  day: string
  values: Record<string, number>
}

export interface SentimentByCategory {
  category: string
  positive: number
  neutral: number
  negative: number
}

export interface Analytics {
  days: number
  total_articles: number
  volume: DailyCount[]
  volume_by_source: SeriesPoint[]
  sources: NameCount[]
  categories: NameCount[]
  languages: NameCount[]
  sentiment: NameCount[]
  sentiment_by_category: SentimentByCategory[]
  keyword_trends: SeriesPoint[]
  top_keywords: NameCount[]
  top_ai_keywords: NameCount[]
  processing: NameCount[]
}

export interface ReportListItem {
  id: number
  report_date: string
  generated_at: string
  article_count: number
  summary_method: string
  headline: string | null
}

export interface ReportDevelopment {
  index: number
  article_id: number
  title: string
  url: string
  source: string
  published_at: string
  category: string | null
  summary: string | null
  summary_method: SummaryMethod | null
}

export interface ReportPayload {
  selection?: string
  developments?: ReportDevelopment[]
  ai_developments?: string[]
  sources?: NameCount[]
  categories?: NameCount[]
  sentiment?: NameCount[]
  keywords?: NameCount[]
  ai_keywords?: NameCount[]
  /** AI overview in another language, present only when it was grounded like the English one. */
  ka?: { overview: string; developments: string[] }
}

export interface Report {
  id: number
  report_date: string
  generated_at: string
  article_count: number
  summary: string | null
  summary_method: string
  model_version: string | null
  payload: ReportPayload
}

export interface Citation {
  index: number
  article_id: number
  title: string
  source: string
  url: string
  published_at: string
  summary: string | null
  summary_method: SummaryMethod | null
}

export interface AISearchResponse {
  mode: 'generative' | 'extractive' | 'insufficient'
  question: string
  answer: string | null
  model: string | null
  generated_at: string
  note: string
  citations: Citation[]
  interpreted_terms: string[]
  date_from: string | null
}

export interface Briefing {
  question_key: string
  question: string
  answer: string | null
  mode: string
  model_version: string | null
  generated_at: string
  window_start: string
  window_end: string
  citations: Citation[]
}

// ---------------------------------------------------------------- Story Intelligence

export interface StoryRef {
  id: number
  article_count: number
  source_count: number
}

export type StoryStatus = 'developing' | 'stable' | 'ended'

export interface StoryPublisher {
  publisher: string
  name: string
  article_count: number
}

/** Title and overview per language from the latest grounded AI analysis. */
export interface StoryAIPreview {
  title: Partial<Record<'ka' | 'en', string>>
  overview: Partial<Record<'ka' | 'en', string>>
  model_version: string | null
  generated_at: string
}

export interface StoryListItem {
  id: number
  /** Rule-chosen headline: the member article closest to the story centroid. */
  headline: string
  representative_article_id: number | null
  category: string | null
  status: StoryStatus
  article_count: number
  /** Distinct publishers; the Georgian and English editions of one outlet count once. */
  source_count: number
  publishers: StoryPublisher[]
  first_published_at: string
  last_published_at: string
  articles_24h: number
  trend_score: number
  activity: DailyCount[]
  ai: StoryAIPreview | null
}

export interface StoryTimelineEntry {
  article_id: number
  title: string
  url: string
  source: SourceRef
  publisher: string
  publisher_name: string
  language: string
  published_at: string
  similarity: number
  method: string
}

export interface StoryTimeline {
  story_id: number
  entries: StoryTimelineEntry[]
  per_day: DailyCount[]
  publishers: StoryPublisher[]
}

export interface StoryCitation {
  n: number
  article_id: number
  title: string
  url: string
  source: SourceRef
  publisher_name: string
  published_at: string
}

export interface CoverageDifference {
  aspect: string
  detail: string
}

/** One language of a grounded analysis. Every claim carries [n] source markers. */
export interface StoryContent {
  title: string
  overview: string
  key_developments: string[]
  main_topics: string[]
  key_facts: string[]
  coverage_differences: CoverageDifference[]
  conflicts: string[]
  uncertain: string[]
  latest_development: string | null
}

export interface StoryAnalysis {
  story_id: number
  method: 'llm'
  model_version: string | null
  generated_at: string
  analysed_article_count: number
  current_article_count: number
  languages: string[]
  content: Partial<Record<'ka' | 'en', StoryContent>>
  sources: StoryCitation[]
  claims_dropped: number
}
