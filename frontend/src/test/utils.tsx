import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render } from '@testing-library/react'
import type { ReactElement } from 'react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { vi } from 'vitest'

import { TooltipProvider } from '@/components/ui/tooltip'

export function renderWithProviders(ui: ReactElement, { path = '/', route = '/' } = {}) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const router = createMemoryRouter([{ path, element: ui }], { initialEntries: [route] })
  return render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <RouterProvider router={router} />
      </TooltipProvider>
    </QueryClientProvider>,
  )
}

/** Route fetch calls by URL substring to canned JSON responses. */
export function mockFetch(routes: Record<string, unknown | (() => Response)>) {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    const key = Object.keys(routes).find((k) => url.includes(k))
    if (!key) return new Response(JSON.stringify({ error: { code: 'not_found', message: 'Not found' } }), { status: 404 })
    const value = routes[key]
    if (typeof value === 'function') return (value as () => Response)()
    return new Response(JSON.stringify(value), { status: 200, headers: { 'Content-Type': 'application/json' } })
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

export const article = (overrides: Record<string, unknown> = {}) => ({
  id: 1,
  title: 'Tourism revenue hits record',
  url: 'https://example.ge/1',
  source: { slug: 'ipn_en', name: 'Interpressnews (English)' },
  language: 'en',
  original_category: null,
  published_at: new Date().toISOString(),
  collected_at: new Date().toISOString(),
  excerpt: null,
  processing_status: 'completed',
  analysis: {
    summary: 'Georgia recorded record tourism revenue in November.',
    summary_method: 'llm',
    category: 'economy',
    category_method: 'llm',
    sentiment: 'positive',
    keywords: ['tourism'],
    model_version: 'qwen3.5-4b-q4_k_m|minilm|article-v3',
    processed_at: new Date().toISOString(),
  },
  matched_keywords: ['Tourism'],
  relevance: null,
  ...overrides,
})
