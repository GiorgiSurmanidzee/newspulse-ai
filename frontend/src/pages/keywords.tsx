import { useQuery } from '@tanstack/react-query'
import { Plus, X } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router'

import { ArticleCard } from '@/components/article-card'
import { RuleBadge } from '@/components/badges'
import { ChartCard, VolumeChart } from '@/components/charts'
import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import { formatDay, formatNumber } from '@/lib/format'
import type { Keyword } from '@/lib/types'
import { cn } from '@/lib/utils'
import { MAX_TERMS, useWatchlist } from '@/lib/watchlist'
import { Trend } from '@/pages/overview'

const DAY_OPTIONS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
]

export function KeywordsPage() {
  const [params, setParams] = useSearchParams()
  const selected = params.get('k') ?? ''
  const days = Number(params.get('days')) || 30
  const keywords = useQuery({ queryKey: ['keywords'], queryFn: ({ signal }) => api.keywords(signal) })

  const set = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params)
    Object.entries(changes).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader
        title="Keyword Monitoring"
        description={
          <>
            Shared keywords are matched in Georgian and English with fixed rules (word stems, aliases, case-sensitive acronyms), not AI.
            Add your own terms to a private watchlist stored only in this browser.
          </>
        }
        actions={<FilterSelect id="k-days" label="Period" value={String(days)} allLabel={null} onChange={(v) => set({ days: v })} options={DAY_OPTIONS} />}
      />
      <div className="grid gap-6 xl:grid-cols-5">
        <div className="xl:col-span-2">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between">
              <CardTitle className="text-base">Monitored keywords</CardTitle>
              <RuleBadge>Rule matching</RuleBadge>
            </CardHeader>
            <CardContent>
              <QueryState query={keywords} label="keywords" isEmpty={(d) => d.length === 0}>
                {(list) => <KeywordTable list={list} selected={selected} onSelect={(slug) => set({ k: slug })} />}
              </QueryState>
            </CardContent>
          </Card>
        </div>
        <div className="space-y-6 xl:col-span-3">
          {selected ? (
            <KeywordDetailView slug={selected} days={days} />
          ) : (
            <EmptyBlock title="Select a keyword">Choose a keyword from the list to see its mention history, related terms and latest articles.</EmptyBlock>
          )}
        </div>
      </div>
      <Watchlist days={days} />
    </>
  )
}

function KeywordTable({ list, selected, onSelect }: { list: Keyword[]; selected: string; onSelect: (slug: string) => void }) {
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead scope="col">Keyword</TableHead>
          <TableHead scope="col" className="text-right">
            7 days
          </TableHead>
          <TableHead scope="col" className="text-right">
            Trend
          </TableHead>
          <TableHead scope="col" className="text-right">
            Articles
          </TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {list.map((k) => (
          <TableRow key={k.slug} className={cn(selected === k.slug && 'bg-accent')} aria-selected={selected === k.slug}>
            <TableCell className="max-w-0 w-1/2">
              <button
                type="button"
                onClick={() => onSelect(k.slug)}
                className="block w-full truncate text-left font-medium hover:text-primary hover:underline focus-visible:underline"
                aria-current={selected === k.slug ? 'true' : undefined}
                title={[k.term, ...k.aliases].join(', ')}
              >
                {k.term}
              </button>
              <span className="text-xs text-muted-foreground">{k.group}</span>
            </TableCell>
            <TableCell className="text-right tabular-nums">{formatNumber(k.mentions_7d)}</TableCell>
            <TableCell className="text-right">
              <Trend pct={k.trend_pct} />
            </TableCell>
            <TableCell className="text-right tabular-nums">{formatNumber(k.article_count)}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function KeywordDetailView({ slug, days }: { slug: string; days: number }) {
  const query = useQuery({ queryKey: ['keyword', slug, days], queryFn: ({ signal }) => api.keyword(slug, days, signal) })
  return (
    <QueryState query={query} label="keyword" loading={<LoadingBlock label="keyword" />}>
      {(k) => (
        <>
          <ChartCard
            title={`“${k.term}” mentions`}
            description={`Mentions per day, last ${days} days · aliases: ${k.aliases.join(', ') || 'none'}`}
            table={{ columns: ['Day', 'Mentions'], rows: k.history.map((h) => [formatDay(h.day), h.count]) }}
          >
            <VolumeChart data={k.history} name="Mentions" />
          </ChartCard>
          <Card>
            <CardHeader>
              <CardTitle className="text-base">Related keywords</CardTitle>
              <CardDescription>Terms that appear in the same articles</CardDescription>
            </CardHeader>
            <CardContent>
              {k.related.length ? (
                <ul className="flex flex-wrap gap-2">
                  {k.related.map((r) => (
                    <li key={`${r.kind}-${r.term}`}>
                      <Badge variant="outline" className={r.kind === 'monitored' ? 'border-primary/30 text-primary' : ''}>
                        {r.term} <span className="text-muted-foreground">· {r.count}</span>
                        <span className="sr-only">{r.kind === 'monitored' ? ' (monitored keyword)' : ' (AI-extracted keyword)'}</span>
                      </Badge>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="text-sm text-muted-foreground">No co-occurring terms yet.</p>
              )}
              <p className="mt-3 text-xs text-muted-foreground">Blue: monitored keywords. Gray: keywords extracted by AI from the same articles.</p>
            </CardContent>
          </Card>
          <section aria-labelledby="kw-articles">
            <div className="mb-3 flex items-center justify-between">
              <h2 id="kw-articles" className="text-lg font-semibold">
                Latest articles
              </h2>
              <Link to={`/news?keyword=${encodeURIComponent(k.slug)}`} className="text-sm font-medium text-primary hover:underline">
                All articles with “{k.term}”
              </Link>
            </div>
            {k.articles.length ? (
              <div className="space-y-3">
                {k.articles.map((a) => (
                  <ArticleCard key={a.id} article={a} compact />
                ))}
              </div>
            ) : (
              <EmptyBlock title="No matching articles in this period" />
            )}
          </section>
        </>
      )}
    </QueryState>
  )
}

function Watchlist({ days }: { days: number }) {
  const { terms, add, remove, restore } = useWatchlist()
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [removed, setRemoved] = useState<{ term: string; index: number } | null>(null)
  const inputRef = useRef<HTMLInputElement>(null)
  const query = useQuery({
    queryKey: ['watch', terms, days],
    queryFn: ({ signal }) => api.watch(terms, days, signal),
    enabled: terms.length > 0,
  })

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const err = add(value)
    setError(err)
    if (!err) {
      setValue('')
      setRemoved(null)
    }
  }
  const onRemove = (term: string, index: number) => {
    remove(term)
    setRemoved({ term, index })
    inputRef.current?.focus()
  }

  return (
    <section className="mt-8" aria-labelledby="watch-heading">
      <Card>
        <CardHeader>
          <CardTitle id="watch-heading" className="text-base">
            My watchlist
          </CardTitle>
          <CardDescription>
            Up to {MAX_TERMS} personal terms, searched across all collected articles. Saved only in this browser, never sent to our database.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form onSubmit={submit} className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Label htmlFor="watch-term" className="mb-1.5 text-xs text-muted-foreground">
                New term
              </Label>
              <Input
                id="watch-term"
                ref={inputRef}
                value={value}
                maxLength={60}
                onChange={(e) => setValue(e.target.value)}
                placeholder="e.g. Anaklia, ბათუმი, Bitcoin"
                aria-invalid={!!error}
                aria-describedby={error ? 'watch-error' : undefined}
                className="bg-card"
                autoComplete="off"
              />
            </div>
            <Button type="submit" disabled={terms.length >= MAX_TERMS}>
              <Plus aria-hidden="true" /> Add term
            </Button>
          </form>
          <div aria-live="polite" className="min-h-5 text-sm">
            {error && (
              <p id="watch-error" className="text-destructive">
                {error}
              </p>
            )}
            {removed && !error && (
              <p>
                Removed “{removed.term}”.{' '}
                <button
                  type="button"
                  className="font-medium text-primary underline"
                  onClick={() => {
                    restore(removed.term, removed.index)
                    setRemoved(null)
                  }}
                >
                  Undo
                </button>
              </p>
            )}
          </div>
          {terms.length === 0 ? (
            <p className="text-sm text-muted-foreground">Your watchlist is empty. Add a company, person or topic above.</p>
          ) : (
            <QueryState query={query} label="watchlist results" loading={<LoadingBlock label="watchlist results" rows={2} />}>
              {(results) => (
                <ul className="grid gap-4 md:grid-cols-2">
                  {terms.map((term, index) => {
                    const r = results.find((x) => x.term === term)
                    return (
                      <li key={term} className="rounded-lg border p-4">
                        <div className="mb-2 flex items-center justify-between gap-2">
                          <p className="truncate font-medium" title={term}>
                            {term}
                          </p>
                          <div className="flex items-center gap-2">
                            <span className="text-sm text-muted-foreground">
                              {r ? `${formatNumber(r.article_count)} articles` : 'No searchable words'}
                            </span>
                            <Button variant="ghost" size="icon-sm" onClick={() => onRemove(term, index)} aria-label={`Remove “${term}” from watchlist`}>
                              <X aria-hidden="true" />
                            </Button>
                          </div>
                        </div>
                        {r && r.latest.length > 0 ? (
                          <ul className="space-y-1.5">
                            {r.latest.slice(0, 3).map((a) => (
                              <li key={a.id} className="truncate text-sm">
                                <Link to={`/articles/${a.id}`} className="hover:text-primary hover:underline" title={a.title}>
                                  {a.title}
                                </Link>
                              </li>
                            ))}
                          </ul>
                        ) : (
                          <p className="text-sm text-muted-foreground">No mentions in the last {days} days.</p>
                        )}
                      </li>
                    )
                  })}
                </ul>
              )}
            </QueryState>
          )}
        </CardContent>
      </Card>
    </section>
  )
}
