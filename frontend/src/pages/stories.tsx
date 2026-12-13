import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { Search, X } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router'

import { RuleBadge } from '@/components/badges'
import { DatePicker } from '@/components/date-picker'
import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { Pagination } from '@/components/pagination'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { StoryRow } from '@/components/story'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { api, type StoryQuery } from '@/lib/api'
import { CATEGORIES, categoryLabel } from '@/lib/format'
import { t } from '@/lib/i18n'

const FILTER_KEYS = ['q', 'category', 'status', 'date_from', 'date_to', 'sort', 'all'] as const
const SORTS: StoryQuery['sort'][] = ['latest', 'coverage', 'trending']

export function StoriesPage() {
  const [params, setParams] = useSearchParams()
  const get = (k: string) => params.get(k) ?? ''
  const page = Math.max(1, Number(params.get('page')) || 1)
  const sort = SORTS.includes(get('sort') as StoryQuery['sort']) ? (get('sort') as StoryQuery['sort']) : 'latest'
  const query: StoryQuery = {
    page,
    page_size: 20,
    q: get('q') || undefined,
    category: get('category') || undefined,
    status: get('status') || undefined,
    date_from: get('date_from') || undefined,
    date_to: get('date_to') || undefined,
    // Default: stories covered by at least two publishers. ?all=1 includes single-publisher ones.
    multi_source: get('all') !== '1',
    sort,
  }
  const stories = useQuery({
    queryKey: ['stories', query],
    queryFn: ({ signal }) => api.stories(query, signal),
    placeholderData: keepPreviousData,
  })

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
        title={t('Story Intelligence')}
        description={t(
          'Articles from different publishers about the same event, grouped into stories. Open a story for its timeline, a comparison of how each publisher covered it and a cited AI analysis.',
        )}
        actions={<RuleBadge>{t('Grouped by similarity rules')}</RuleBadge>}
      />
      <Card className="mb-6 gap-5 py-5 shadow-xs">
        <CardContent className="space-y-5 px-5">
          <SearchForm initial={get('q')} onSearch={(q) => update({ q })} key={get('q')} />
          <form
            aria-label={t('Filter stories')}
            onSubmit={(e) => e.preventDefault()}
            className="grid grid-cols-1 gap-4 min-[420px]:grid-cols-2 lg:grid-cols-5"
          >
            <FilterSelect
              id="s-category"
              label={t('Category')}
              value={get('category')}
              onChange={(v) => update({ category: v })}
              options={CATEGORIES.map((c) => ({ value: c, label: categoryLabel(c) }))}
            />
            <FilterSelect
              id="s-status"
              label={t('Status')}
              value={get('status')}
              onChange={(v) => update({ status: v })}
              options={[
                { value: 'developing', label: t('Developing') },
                { value: 'stable', label: t('Stable') },
                { value: 'ended', label: t('Ended') },
              ]}
            />
            <DatePicker id="s-from" label={t('From')} value={get('date_from')} max={get('date_to')} onChange={(v) => update({ date_from: v })} />
            <DatePicker id="s-to" label={t('To')} value={get('date_to')} min={get('date_from')} onChange={(v) => update({ date_to: v })} />
            <FilterSelect
              id="s-sort"
              label={t('Sort')}
              value={sort ?? 'latest'}
              allLabel={null}
              onChange={(v) => update({ sort: v === 'latest' ? '' : v })}
              options={[
                { value: 'latest', label: t('Latest activity') },
                { value: 'coverage', label: t('Most publishers') },
                { value: 'trending', label: t('Trending (24 hours)') },
              ]}
            />
          </form>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
            <div className="flex items-center gap-2.5">
              <Checkbox
                id="s-multi"
                checked={get('all') !== '1'}
                onCheckedChange={(v) => update({ all: v === true ? '' : '1' })}
              />
              <Label htmlFor="s-multi" className="text-sm font-normal">
                {t('Only stories covered by two or more publishers')}
              </Label>
            </div>
            {active && (
              <Button variant="ghost" size="sm" onClick={() => setParams(new URLSearchParams())}>
                <X aria-hidden="true" /> {t('Clear all filters')}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>

      <QueryState
        query={stories}
        label={t('stories')}
        loading={<LoadingBlock label={t('stories')} rows={5} />}
        isEmpty={(d) => d.items.length === 0}
        empty={
          <EmptyBlock title={t('No stories match these filters')}>
            {active
              ? t('Try removing a filter, or include stories from a single publisher.')
              : t('Stories appear once two or more articles about the same event have been collected.')}
          </EmptyBlock>
        }
      >
        {(d) => (
          <div aria-busy={stories.isFetching}>
            <ul className="space-y-3">
              {d.items.map((s) => (
                <li key={s.id}>
                  <StoryRow story={s} />
                </li>
              ))}
            </ul>
            <Pagination page={d.page} pages={d.pages} total={d.total} countLabel={(n) => t('{n} stories', { n })} onPage={(p) => update({ page: String(p) })} />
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
    <form role="search" onSubmit={submit} className="flex gap-2">
      <Label htmlFor="stories-q" className="sr-only">
        {t('Search stories')}
      </Label>
      <div className="relative flex-1">
        <Search className="pointer-events-none absolute top-1/2 left-3.5 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <Input
          id="stories-q"
          type="search"
          name="q"
          value={value}
          maxLength={200}
          onChange={(e) => setValue(e.target.value)}
          placeholder={t('Search headlines in Georgian or English')}
          className="h-10 bg-background pl-10 text-base md:text-base"
          autoComplete="off"
        />
      </div>
      <Button type="submit" size="lg">
        {t('Search')}
      </Button>
    </form>
  )
}
