import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { formatRelative, sentimentLabel } from '@/lib/format'
import { setLang, t } from '@/lib/i18n'
import { KA } from '@/lib/i18n-ka'
import { SearchPage } from '@/pages/search'

import { mockFetch, renderWithProviders } from './utils'

// Every literal passed to t() in the app must have a Georgian entry, so a new
// string cannot silently fall back to English in the default language.
const sources = import.meta.glob(['../**/*.{ts,tsx}', '!../test/**', '!../lib/i18n-ka.ts'], {
  query: '?raw',
  import: 'default',
  eager: true,
}) as Record<string, string>

describe('Georgian interface', () => {
  it('has a translation for every t() string', () => {
    const missing: string[] = []
    for (const [file, code] of Object.entries(sources)) {
      for (const m of code.matchAll(/\bt\(\s*(?:'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)")/g)) {
        const key = (m[1] ?? m[2]).replace(/\\'/g, "'")
        if (!(key in KA)) missing.push(`${file}: ${key}`)
      }
    }
    expect(missing).toEqual([])
  })

  it('keeps placeholders in translations', () => {
    const vars = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort()
    const broken = Object.entries(KA).filter(([en, ka]) => vars(en).join() !== vars(ka).join())
    expect(broken).toEqual([])
  })

  it('renders Georgian by default and formats dates in Georgian', async () => {
    setLang('ka')
    mockFetch({ '/ai/briefings': [] })
    renderWithProviders(<SearchPage />)
    expect(screen.getByRole('heading', { level: 1, name: 'AI ძიება' })).toBeInTheDocument()
    expect(screen.getByLabelText('თქვენი კითხვა')).toBeInTheDocument()
    expect(t('{n} articles', { n: 3 })).toBe('3 სტატია')
    expect(sentimentLabel('positive')).toBe(KA.Positive)
    expect(formatRelative(new Date(Date.now() - 3 * 3600_000).toISOString())).toBe('3 საათის წინ')
  })
})
