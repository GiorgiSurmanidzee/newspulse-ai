import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'

import { ArticleCard } from '@/components/article-card'
import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { Pagination } from '@/components/pagination'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api, type ArticleQuery } from '@/lib/api'
import { CATEGORIES, categoryLabel } from '@/lib/format'

const FILTER_KEYS = ['q', 'source', 'category', 'sentiment', 'language', 'keyword', 'date_from', 'date_to', 'sort'] as const

export function NewsPage() {
  const [params, setParams] = useSearchParams()
  const get = (k: string) => params.get(k) ?? ''
  const page = Math.max(1, Number(params.get('page')) || 1)
  const query: ArticleQuery = {
    page,
    page_size: 20,
    q: get('q') || undefined,
    source: get('source') ? [get('source')] : undefined,
    category: get('category') || undefined,
    sentiment: get('sentiment') || undefined,
    language: get('language') || undefined,
    keyword: get('keyword') || undefined,
    date_from: get('date_from') || undefined,
    date_to: get('date_to') || undefined,
    sort: (get('sort') as ArticleQuery['sort']) || (get('q') ? 'relevance' : 'newest'),
  }
  const articles = useQuery({
    queryKey: ['articles', query],
    queryFn: ({ signal }) => api.articles(query, signal),
    placeholderData: keepPreviousData,
  })
  const sources = useQuery({ queryKey: ['sources'], queryFn: ({ signal }) => api.sources(signal) })

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params)
    for (const [k, v] of Object.entries(changes)) {
      if (v) next.set(k, v)
      else next.delete(k)
    }
    if (!('page' in changes)) next.delete('page')
    setParams(next)
  }
  const active = FILTER_KEYS.some((k) => params.get(k))

  return (
    <>
      <PageHeader
        title="News Feed"
        description="Every collected article with its AI analysis. Headlines link to the original publisher; we store only short metadata, never full articles."
      />
      <SearchForm initial={get('q')} onSearch={(q) => update({ q, sort: '' })} key={get('q')} />

      <form aria-label="Filter articles" onSubmit={(e) => e.preventDefault()} className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-7">
        <FilterSelect
          id="f-source"
          label="Source"
          value={get('source')}
          onChange={(v) => update({ source: v })}
          options={(sources.data ?? []).map((s) => ({ value: s.slug, label: s.name }))}
        />
        <FilterSelect
          id="f-category"
          label="Category"
          value={get('category')}
          onChange={(v) => update({ category: v })}
          options={CATEGORIES.map((c) => ({ value: c, label: categoryLabel(c) }))}
        />
        <FilterSelect
          id="f-sentiment"
          label="Sentiment"
          value={get('sentiment')}
          onChange={(v) => update({ sentiment: v })}
          options={[
            { value: 'positive', label: 'Positive' },
            { value: 'neutral', label: 'Neutral' },
            { value: 'negative', label: 'Negative' },
          ]}
        />
        <FilterSelect
          id="f-language"
          label="Language"
          value={get('language')}
          onChange={(v) => update({ language: v })}
          options={[
            { value: 'ka', label: 'Georgian' },
            { value: 'en', label: 'English' },
          ]}
        />
        <DateField id="f-from" label="From" value={get('date_from')} max={get('date_to')} onChange={(v) => update({ date_from: v })} />
        <DateField id="f-to" label="To" value={get('date_to')} min={get('date_from')} onChange={(v) => update({ date_to: v })} />
        <FilterSelect
          id="f-sort"
          label="Sort"
          value={query.sort ?? 'newest'}
          allLabel={null}
          onChange={(v) => update({ sort: v })}
          options={[
            { value: 'newest', label: 'Newest first' },
            { value: 'oldest', label: 'Oldest first' },
            ...(get('q') ? [{ value: 'relevance', label: 'Most relevant' }] : []),
          ]}
        />
      </form>
      {active && (
        <div className="mb-4 flex flex-wrap items-center gap-2 text-sm">
          {get('keyword') && <span className="text-muted-foreground">Keyword: {get('keyword')}</span>}
          <Button variant="ghost" size="sm" onClick={() => setParams(new URLSearchParams())}>
            <X aria-hidden="true" /> Clear all filters
          </Button>
        </div>
      )}

      <QueryState
        query={articles}
        label="articles"
        loading={<LoadingBlock label="articles" rows={5} />}
        isEmpty={(d) => d.items.length === 0}
        empty={
          <EmptyBlock title="No articles match these filters">
            {active ? 'Try removing a filter or searching for a broader term.' : 'Collection has not produced articles yet.'}
          </EmptyBlock>
        }
      >
        {(d) => (
          <div aria-busy={articles.isFetching}>
            <ul className="space-y-3">
              {d.items.map((a) => (
                <li key={a.id}>
                  <ArticleCard article={a} />
                </li>
              ))}
            </ul>
            <Pagination page={d.page} pages={d.pages} total={d.total} noun="articles" onPage={(p) => update({ page: String(p) })} />
          </div>
        )}
      </QueryState>
    </>
  )
}

function SearchForm({ initial, onSearch }: { initial: string; onSearch: (q: string) => void }) {
  const [value, setValue] = useState(initial)
  const submit = (e: FormEvent) => {
    e.preventDefault()
    onSearch(value.trim())
  }
  return (
    <form role="search" onSubmit={submit} className="mb-4 flex gap-2">
      <Label htmlFor="news-q" className="sr-only">
        Search articles
      </Label>
      <div className="relative flex-1">
        <Search className="pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input
          id="news-q"
          type="search"
          name="q"
          value={value}
          maxLength={200}
          onChange={(e) => setValue(e.target.value)}
          placeholder="Search in Georgian or English, e.g. ინფლაცია or tourism"
          className="bg-card pl-9"
          autoComplete="off"
        />
      </div>
      <Button type="submit">Search</Button>
    </form>
  )
}

function DateField({
  id,
  label,
  value,
  onChange,
  min,
  max,
}: {
  id: string
  label: string
  value: string
  onChange: (v: string) => void
  min?: string
  max?: string
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1.5">
      <Label htmlFor={id} className="text-xs text-muted-foreground">
        {label}
      </Label>
      <Input id={id} type="date" value={value} min={min || undefined} max={max || undefined} onChange={(e) => onChange(e.target.value)} className="bg-card focus:border-ring focus:ring-3 focus:ring-ring/50" />
    </div>
  )
}
