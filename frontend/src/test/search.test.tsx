import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { SearchPage } from '@/pages/search'
import { mockFetch, renderWithProviders } from '@/test/utils'

const citation = {
  index: 1,
  article_id: 7,
  title: 'National Bank keeps the refinancing rate',
  source: 'Business Media Georgia (bm.ge)',
  url: 'https://bm.ge/news/7',
  published_at: new Date().toISOString(),
  summary: 'The National Bank kept the rate at 8%.',
  summary_method: 'llm',
}

const response = (mode: string, answer: string | null) => ({
  mode,
  question: 'National Bank rate',
  answer,
  model: mode === 'generative' ? 'qwen3.5-4b' : null,
  generated_at: new Date().toISOString(),
  note: 'note text',
  citations: mode === 'insufficient' ? [] : [citation],
  interpreted_terms: ['national', 'bank', 'rate'],
  date_from: null,
})

async function ask(question: string) {
  await userEvent.type(screen.getByLabelText('Your question'), question)
  await userEvent.click(screen.getByRole('button', { name: 'Ask' }))
}

afterEach(() => vi.unstubAllGlobals())

describe('AI Search', () => {
  it('never presents extractive results as an AI answer', async () => {
    mockFetch({ '/ai/briefings': [], '/ai/search': response('extractive', null) })
    renderWithProviders(<SearchPage />)
    await ask('National Bank rate')
    expect(await screen.findByText('Search results — no generated answer')).toBeInTheDocument()
    expect(screen.queryByText('AI-generated answer')).toBeNull()
    expect(screen.getByRole('link', { name: citation.title })).toHaveAttribute('href', '/articles/7')
  })

  it('labels generative answers with the model and links citations', async () => {
    mockFetch({ '/ai/briefings': [], '/ai/search': response('generative', 'The rate stayed at 8% [1].') })
    renderWithProviders(<SearchPage />)
    await ask('National Bank rate')
    expect(await screen.findByText('AI-generated answer')).toBeInTheDocument()
    expect(screen.getByText('qwen3.5-4b')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'source 1' })).toHaveAttribute('href', '#cite-1')
  })

  it('says when information is insufficient', async () => {
    mockFetch({ '/ai/briefings': [], '/ai/search': response('insufficient', null) })
    renderWithProviders(<SearchPage />)
    await ask('volcano on Mars')
    expect(await screen.findByText('Not enough information')).toBeInTheDocument()
  })

  it('validates short questions without calling the API', async () => {
    const fetchMock = mockFetch({ '/ai/briefings': [] })
    renderWithProviders(<SearchPage />)
    await ask('x')
    expect(screen.getByText('Ask a question of at least 3 characters.')).toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes('/ai/search'))).toBe(false)
  })

  it('shows the rate-limit message from the API', async () => {
    mockFetch({
      '/ai/briefings': [],
      '/ai/search': () => new Response(JSON.stringify({ error: { code: 'rate_limited', message: 'x' } }), { status: 429 }),
    })
    renderWithProviders(<SearchPage />)
    await ask('National Bank rate')
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many requests')
  })
})
