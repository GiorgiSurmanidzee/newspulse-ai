import type {
  AISearchResponse,
  Analytics,
  Article,
  ArticleDetail,
  Briefing,
  Dashboard,
  Keyword,
  KeywordDetail,
  Page,
  Report,
  ReportListItem,
  Run,
  RunDetail,
  Source,
  StoryAnalysis,
  StoryListItem,
  StoryTimeline,
  WatchTerm,
} from './types'
import { t, tData } from './i18n'

export const API_URL = (import.meta.env.VITE_API_URL ?? 'http://localhost:8000').replace(/\/$/, '')

/** An API failure with a message that is safe to show to users. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

type Params = Record<string, string | number | boolean | string[] | null | undefined>

function buildUrl(path: string, params?: Params): string {
  const url = new URL(`${API_URL}/api/v1${path}`)
  for (const [key, value] of Object.entries(params ?? {})) {
    if (value === undefined || value === null || value === '') continue
    if (Array.isArray(value)) value.forEach((v) => url.searchParams.append(key, v))
    else url.searchParams.set(key, String(value))
  }
  return url.toString()
}

async function request<T>(path: string, init?: RequestInit & { params?: Params }): Promise<T> {
  let response: Response
  try {
    response = await fetch(buildUrl(path, init?.params), {
      ...init,
      headers: { Accept: 'application/json', ...(init?.body ? { 'Content-Type': 'application/json' } : {}) },
    })
  } catch {
    throw new ApiError(0, 'network_error', t('Could not reach the NewsPulse API. Check your connection and try again.'))
  }
  if (!response.ok) {
    let code = 'http_error'
    let message = t('Request failed ({status}).', { status: response.status })
    try {
      const body = (await response.json()) as { error?: { code?: string; message?: string } }
      code = body.error?.code ?? code
      message = body.error?.message ? tData(body.error.message) : message
    } catch {
      /* non-JSON error body: keep the generic message */
    }
    if (response.status === 429) message = t('Too many requests. Please wait a minute and try again.')
    throw new ApiError(response.status, code, message)
  }
  return (await response.json()) as T
}

export interface ArticleQuery {
  page?: number
  page_size?: number
  q?: string
  source?: string[]
  category?: string
  sentiment?: string
  language?: string
  keyword?: string
  date_from?: string
  date_to?: string
  sort?: 'newest' | 'oldest' | 'relevance'
}

export interface StoryQuery {
  page?: number
  page_size?: number
  q?: string
  category?: string
  status?: string
  multi_source?: boolean
  date_from?: string
  date_to?: string
  sort?: 'latest' | 'coverage' | 'trending'
}

/** Server-side sort keys for the runs table (the API accepts only these). */
export type RunSortKey =
  | 'started_at'
  | 'status'
  | 'duration_ms'
  | 'articles_inserted'
  | 'duplicates_skipped'
  | 'analyses_completed'
  | 'error_count'

export const api = {
  dashboard: (signal?: AbortSignal) => request<Dashboard>('/dashboard', { signal }),
  articles: (query: ArticleQuery, signal?: AbortSignal) =>
    request<Page<Article>>('/articles', { params: { ...query }, signal }),
  article: (id: number, signal?: AbortSignal) => request<ArticleDetail>(`/articles/${id}`, { signal }),
  sources: (signal?: AbortSignal) => request<Source[]>('/sources', { signal }),
  keywords: (signal?: AbortSignal) => request<Keyword[]>('/keywords', { signal }),
  keyword: (slug: string, days: number, signal?: AbortSignal) =>
    request<KeywordDetail>(`/keywords/${encodeURIComponent(slug)}`, { params: { days }, signal }),
  watch: (terms: string[], days: number, signal?: AbortSignal) =>
    request<WatchTerm[]>('/keywords/watch', { params: { terms, days }, signal }),
  analytics: (days: number, signal?: AbortSignal) =>
    request<Analytics>('/analytics', { params: { days }, signal }),
  reports: (page: number, signal?: AbortSignal) =>
    request<Page<ReportListItem>>('/reports', { params: { page, page_size: 30 }, signal }),
  report: (id: number, signal?: AbortSignal) => request<Report>(`/reports/${id}`, { signal }),
  aiSearch: (question: string, days: number) =>
    request<AISearchResponse>('/ai/search', {
      method: 'POST',
      body: JSON.stringify({ question, days }),
    }),
  briefings: (signal?: AbortSignal) => request<Briefing[]>('/ai/briefings', { signal }),
  runs: (page: number, jobType?: string, signal?: AbortSignal, sort?: RunSortKey, order?: 'asc' | 'desc') =>
    request<Page<Run>>('/collection-runs', { params: { page, page_size: 25, job_type: jobType, sort, order }, signal }),
  run: (id: number, signal?: AbortSignal) => request<RunDetail>(`/collection-runs/${id}`, { signal }),
  stories: (query: StoryQuery, signal?: AbortSignal) =>
    request<Page<StoryListItem>>('/stories', { params: { ...query }, signal }),
  story: (id: number, signal?: AbortSignal) => request<StoryListItem>(`/stories/${id}`, { signal }),
  storyArticles: (id: number, signal?: AbortSignal) => request<Article[]>(`/stories/${id}/articles`, { signal }),
  storyTimeline: (id: number, signal?: AbortSignal) => request<StoryTimeline>(`/stories/${id}/timeline`, { signal }),
  storyAnalysis: (id: number, signal?: AbortSignal) => request<StoryAnalysis>(`/stories/${id}/analysis`, { signal }),
}
