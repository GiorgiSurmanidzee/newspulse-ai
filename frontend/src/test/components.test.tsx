import { useQuery } from '@tanstack/react-query'
import { act, renderHook, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ArticleCard } from '@/components/article-card'
import { QueryState } from '@/components/query-state'
import { api, ApiError } from '@/lib/api'
import { formatDuration, formatRelative, modelName } from '@/lib/format'
import type { Article } from '@/lib/types'
import { MAX_TERMS, useWatchlist } from '@/lib/watchlist'
import { CitedText } from '@/pages/reports'
import { article, mockFetch, renderWithProviders } from '@/test/utils'

afterEach(() => vi.unstubAllGlobals())

describe('format helpers', () => {
  it('formats relative times and durations', () => {
    const now = Date.parse('2026-12-12T12:00:00Z')
    expect(formatRelative('2026-12-12T11:59:30Z', now)).toBe('just now')
    expect(formatRelative('2026-12-12T09:00:00Z', now)).toBe('3 hours ago')
    expect(formatDuration(2500)).toBe('2.5 s')
    expect(formatDuration(null)).toBe('—')
    expect(modelName('qwen3.5-4b|minilm|article-v3')).toBe('qwen3.5-4b')
  })
})

describe('CitedText', () => {
  it('links only citation numbers that exist', () => {
    renderWithProviders(<CitedText text="Rates held [2]. Invented [9]." valid={new Set([1, 2])} />)
    expect(screen.getByRole('link', { name: 'source 2' })).toHaveAttribute('href', '#story-2')
    expect(screen.queryByRole('link', { name: 'source 9' })).toBeNull()
    expect(screen.getByText('9')).toBeInTheDocument()
  })
})

describe('ArticleCard', () => {
  it('labels AI summaries and links to the publisher', async () => {
    renderWithProviders(<ArticleCard article={article() as Article} />)
    expect(screen.getByText('AI summary')).toBeInTheDocument()
    expect(screen.getByText('Positive')).toBeInTheDocument()
    const original = screen.getByRole('link', { name: /Read at Interpressnews/ })
    expect(original).toHaveAttribute('target', '_blank')
    expect(original).toHaveAttribute('rel', expect.stringContaining('noopener'))
  })

  it('shows no summary label when there is no analysis yet', () => {
    renderWithProviders(<ArticleCard article={article({ analysis: null }) as Article} />)
    expect(screen.getByText('Awaiting analysis')).toBeInTheDocument()
    expect(screen.queryByText('AI summary')).toBeNull()
  })
})

describe('QueryState', () => {
  function Probe({ fail }: { fail: boolean }) {
    const q = useQuery({
      queryKey: ['probe', fail],
      queryFn: async () => {
        if (fail) throw new ApiError(503, 'unavailable', 'Service temporarily unavailable')
        return [] as number[]
      },
    })
    return (
      <QueryState query={q} label="things" isEmpty={(d) => d.length === 0}>
        {() => <p>data</p>}
      </QueryState>
    )
  }

  it('shows the safe API error message with a retry button', async () => {
    renderWithProviders(<Probe fail />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Service temporarily unavailable')
    expect(screen.getByRole('button', { name: /Try again/ })).toBeInTheDocument()
  })

  it('shows the empty state', async () => {
    renderWithProviders(<Probe fail={false} />)
    expect(await screen.findByText('Nothing here yet: things')).toBeInTheDocument()
  })
})

describe('api client', () => {
  it('turns the error envelope into an ApiError and maps 429', async () => {
    mockFetch({
      '/articles/5': () =>
        new Response(JSON.stringify({ error: { code: 'not_found', message: 'Article not found' } }), { status: 404 }),
      '/dashboard': () => new Response('{}', { status: 429 }),
    })
    await expect(api.article(5)).rejects.toMatchObject({ status: 404, message: 'Article not found' })
    await expect(api.dashboard()).rejects.toMatchObject({ status: 429, message: expect.stringContaining('Too many requests') })
  })

  it('reports network failures in plain words', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(api.sources()).rejects.toMatchObject({ code: 'network_error' })
  })

  it('repeats array params', async () => {
    const fetchMock = mockFetch({ '/keywords/watch': [] })
    await api.watch(['TBC', 'ბანკი'], 30)
    const url = new URL(String(fetchMock.mock.calls[0][0]))
    expect(url.searchParams.getAll('terms')).toEqual(['TBC', 'ბანკი'])
  })
})

describe('watchlist', () => {
  it('validates, caps, removes and restores terms', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => void expect(result.current.add('x')).toMatch(/at least 2/))
    act(() => void expect(result.current.add('  Anaklia   port ')).toBeNull())
    expect(result.current.terms).toEqual(['Anaklia port'])
    act(() => void expect(result.current.add('anaklia PORT')).toMatch(/already/))
    for (const t of ['b1', 'b2', 'b3', 'b4']) act(() => void result.current.add(t))
    expect(result.current.terms).toHaveLength(MAX_TERMS)
    act(() => void expect(result.current.add('one more')).toMatch(/up to 5/))
    act(() => result.current.remove('b2'))
    expect(result.current.terms).not.toContain('b2')
    act(() => result.current.restore('b2', 2))
    expect(result.current.terms[2]).toBe('b2')
    expect(JSON.parse(localStorage.getItem('newspulse.watchlist.v1') ?? '[]')).toHaveLength(5)
  })
})

describe('user interaction', () => {
  it('ArticleCard title is a keyboard-reachable link', async () => {
    renderWithProviders(<ArticleCard article={article() as Article} />)
    await userEvent.tab()
    expect(screen.getByRole('link', { name: 'Tourism revenue hits record' })).toHaveFocus()
  })
})
