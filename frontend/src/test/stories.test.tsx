import { screen, within } from '@testing-library/react'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'

import { ArticleCard } from '@/components/article-card'
import { setLang } from '@/lib/i18n'
import { byPublisher, contentFor, groupByDay, storyTitle, stripCitations } from '@/lib/stories'
import type { Article, StoryAnalysis, StoryListItem, StoryTimelineEntry } from '@/lib/types'
import { StoryPage } from '@/pages/story'
import { article, mockFetch, renderWithProviders } from '@/test/utils'

beforeAll(() => setLang('en'))
afterEach(() => vi.unstubAllGlobals())

const entry = (id: number, published_at: string, publisher = 'bm.ge', language = 'ka'): StoryTimelineEntry => ({
  article_id: id,
  title: `Headline ${id}`,
  url: `https://example.ge/${id}`,
  source: { slug: publisher === 'bm.ge' ? 'bm_ge' : language === 'en' ? 'ipn_en' : 'ipn_ka', name: publisher },
  publisher,
  publisher_name: publisher === 'bm.ge' ? 'Business Media Georgia' : 'Interpressnews',
  language,
  published_at,
  similarity: 0.8,
  method: 'similarity',
})

const story = (overrides: Partial<StoryListItem> = {}): StoryListItem => ({
  id: 7,
  headline: 'Roof collapses at a shop in Keda',
  representative_article_id: 1,
  category: 'society',
  status: 'developing',
  article_count: 3,
  source_count: 2,
  publishers: [
    { publisher: 'bm.ge', name: 'Business Media Georgia', article_count: 1 },
    { publisher: 'interpressnews.ge', name: 'Interpressnews', article_count: 2 },
  ],
  first_published_at: '2026-12-12T08:00:00Z',
  last_published_at: '2026-12-12T21:30:00Z',
  articles_24h: 3,
  trend_score: 4.5,
  activity: [],
  ai: null,
  ...overrides,
})

const analysis: StoryAnalysis = {
  story_id: 7,
  method: 'llm',
  model_version: 'qwen3.5-4b-q4_k_m|story-v1',
  generated_at: '2026-12-12T22:00:00Z',
  analysed_article_count: 2,
  current_article_count: 3,
  languages: ['en'],
  content: {
    en: {
      title: 'Shop roof collapse in Keda',
      overview: 'A shop roof collapsed in Keda [1]. Rescue work continued overnight [2].',
      key_developments: ['Rescuers reached the site [1].'],
      main_topics: ['Keda'],
      key_facts: [],
      coverage_differences: [{ aspect: 'Casualties', detail: 'BM reports two injured [1]; IPN reports three [2].' }],
      conflicts: ['The number of injured differs between reports [1][2].'],
      uncertain: [],
      latest_development: null,
    },
  },
  sources: [
    { n: 1, article_id: 1, title: 'Headline 1', url: 'https://example.ge/1', source: { slug: 'bm_ge', name: 'BM' }, publisher_name: 'Business Media Georgia', published_at: '2026-12-12T08:00:00Z' },
    { n: 2, article_id: 2, title: 'Headline 2', url: 'https://example.ge/2', source: { slug: 'ipn_ka', name: 'IPN' }, publisher_name: 'Interpressnews', published_at: '2026-12-12T09:00:00Z' },
  ],
  claims_dropped: 1,
}

describe('story helpers', () => {
  it('groups the timeline by Tbilisi day, oldest first', () => {
    // 21:30 UTC on the 12th is already the 13th in Tbilisi (UTC+4).
    const days = groupByDay([entry(3, '2026-12-12T21:30:00Z'), entry(1, '2026-12-12T08:00:00Z'), entry(2, '2026-12-12T09:00:00Z')])
    expect(days.map((d) => [d.day, d.entries.map((e) => e.article_id)])).toEqual([
      ['2026-12-12', [1, 2]],
      ['2026-12-13', [3]],
    ])
  })

  it('groups language editions of one publisher together, earliest reporter first', () => {
    const groups = byPublisher([
      entry(2, '2026-12-12T09:00:00Z', 'interpressnews.ge', 'ka'),
      entry(1, '2026-12-12T08:00:00Z', 'bm.ge'),
      entry(3, '2026-12-12T10:00:00Z', 'interpressnews.ge', 'en'),
    ])
    expect(groups.map((g) => [g.publisher, g.entries.length, g.languages])).toEqual([
      ['bm.ge', 1, ['ka']],
      ['interpressnews.ge', 2, ['ka', 'en']],
    ])
  })

  it('prefers the interface language and falls back to the other one', () => {
    expect(contentFor(analysis, 'en')?.fallback).toBe(false)
    expect(contentFor(analysis, 'ka')).toMatchObject({ lang: 'en', fallback: true })
    expect(storyTitle(story(), 'ka')).toEqual({ text: 'Roof collapses at a shop in Keda', ai: false })
    const withAi = story({ ai: { title: { ka: 'ქედის ინციდენტი' }, overview: {}, model_version: 'm', generated_at: '' } })
    expect(storyTitle(withAi, 'en')).toEqual({ text: 'ქედის ინციდენტი', lang: 'ka', ai: true })
    expect(stripCitations('Roof collapsed [1, 2]. Work continued [3].')).toBe('Roof collapsed. Work continued.')
  })
})

describe('StoryPage', () => {
  it('shows the cited analysis, the comparison and the timeline', async () => {
    mockFetch({
      '/stories/7/timeline': {
        story_id: 7,
        entries: [entry(1, '2026-12-12T08:00:00Z'), entry(2, '2026-12-12T09:00:00Z', 'interpressnews.ge'), entry(3, '2026-12-12T21:30:00Z', 'interpressnews.ge', 'en')],
        per_day: [{ day: '2026-12-12', count: 2 }, { day: '2026-12-13', count: 1 }],
        publishers: story().publishers,
      },
      '/stories/7/analysis': analysis,
      '/stories/7': story({ ai: { title: {}, overview: {}, model_version: 'qwen3.5-4b-q4_k_m', generated_at: '2026-12-12T22:00:00Z' } }),
    })
    renderWithProviders(<StoryPage />, { path: '/stories/:id', route: '/stories/7' })

    expect(await screen.findByRole('heading', { level: 1, name: 'Roof collapses at a shop in Keda' })).toBeInTheDocument()
    await screen.findByText(/Written from 2 of the 3 articles/)
    const ai = screen.getByRole('region', { name: 'AI analysis' })
    expect(within(ai).getByText('AI summary')).toBeInTheDocument() // model label
    expect(within(ai).getAllByRole('link', { name: 'source 1' })[0]).toHaveAttribute('href', '#src-1')
    expect(within(ai).getByText(/Written from 2 of the 3 articles/)).toBeInTheDocument()
    expect(within(ai).getByText(/1 statements that could not be matched/)).toBeInTheDocument()

    const comparison = await screen.findByRole('region', { name: 'How publishers covered it' })
    expect(within(comparison).getByText(/First to report/)).toBeInTheDocument()
    expect(within(comparison).getByText('Conflicting reports')).toBeInTheDocument()
    expect(within(comparison).getByText('Casualties')).toBeInTheDocument()

    const timeline = screen.getByRole('region', { name: 'Coverage timeline' })
    expect(within(timeline).getAllByRole('link', { name: /Headline/ }).map((a) => a.textContent)).toEqual([
      'Headline 1',
      'Headline 2',
      'Headline 3',
    ])
    expect(within(timeline).getAllByText(/Read at/)[0]).toBeInTheDocument()
  })

  it('explains a missing analysis and still shows the timeline', async () => {
    mockFetch({
      '/stories/7/timeline': { story_id: 7, entries: [entry(1, '2026-12-12T08:00:00Z'), entry(2, '2026-12-12T09:00:00Z')], per_day: [], publishers: [] },
      '/stories/7': story({ source_count: 1 }),
    })
    renderWithProviders(<StoryPage />, { path: '/stories/:id', route: '/stories/7' })
    expect(await screen.findByText(/written only for stories covered by two or more publishers/)).toBeInTheDocument()
    expect(await screen.findByText('Only one publisher has covered this story so far.')).toBeInTheDocument()
  })
})

describe('StoryPage with an invalid id', () => {
  it('shows not found instead of loading forever', () => {
    mockFetch({})
    renderWithProviders(<StoryPage />, { path: '/stories/:id', route: '/stories/abc' })
    expect(screen.getByText('This story does not exist.')).toBeInTheDocument()
  })
})

describe('ArticleCard story link', () => {
  it('links to the story when the article belongs to one', () => {
    renderWithProviders(<ArticleCard article={article({ story: { id: 7, article_count: 3, source_count: 2 } }) as Article} />)
    const links = screen.getAllByRole('link', { name: 'Story covered by 2 publishers' })
    expect(links[0]).toHaveAttribute('href', '/stories/7')
  })
})
