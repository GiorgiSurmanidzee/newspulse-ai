import { useQuery } from '@tanstack/react-query'
import { Bot, ExternalLink, Info } from 'lucide-react'
import { Link, useParams } from 'react-router'

import { CategoryBadge, MethodBadge, RuleBadge } from '@/components/badges'
import { BarList } from '@/components/charts'
import { PageHeader } from '@/components/layout'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '@/lib/api'
import { categoryLabel, formatDate, formatDateTime, formatNumber, modelName } from '@/lib/format'
import type { Report } from '@/lib/types'
import { cn } from '@/lib/utils'

export function ReportsPage() {
  const { id } = useParams()
  const list = useQuery({ queryKey: ['reports'], queryFn: ({ signal }) => api.reports(1, signal) })
  const selectedId = id ? Number(id) : list.data?.items[0]?.id
  return (
    <>
      <PageHeader
        title="AI Reports"
        description="A daily brief for each day (Tbilisi time), built automatically after midnight. Statistics and the list of key stories are selected by fixed rules; the overview text is written by a local open LLM from those stories and cites them."
      />
      <QueryState
        query={list}
        label="reports"
        loading={<LoadingBlock label="reports" />}
        isEmpty={(d) => d.items.length === 0}
        empty={<EmptyBlock title="No reports yet">The first report is created after the first full day of collection.</EmptyBlock>}
      >
        {(d) => (
          <div className="grid gap-6 lg:grid-cols-4">
            <nav aria-label="Reports by date" className="lg:col-span-1">
              <ul className="flex gap-2 overflow-x-auto pb-2 lg:flex-col lg:overflow-visible">
                {d.items.map((r) => (
                  <li key={r.id} className="shrink-0">
                    <Link
                      to={`/reports/${r.id}`}
                      aria-current={r.id === selectedId ? 'page' : undefined}
                      className={cn(
                        'block rounded-md border bg-card px-3 py-2 text-sm hover:border-primary/40',
                        r.id === selectedId && 'border-primary bg-accent',
                      )}
                    >
                      <span className="block font-medium">{formatDate(`${r.report_date}T12:00:00Z`)}</span>
                      <span className="text-xs text-muted-foreground">
                        {formatNumber(r.article_count)} articles{r.summary_method === 'llm' ? ' · AI overview' : ''}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            </nav>
            <div className="lg:col-span-3">{selectedId ? <ReportView id={selectedId} /> : null}</div>
          </div>
        )}
      </QueryState>
    </>
  )
}

function ReportView({ id }: { id: number }) {
  const query = useQuery({ queryKey: ['report', id], queryFn: ({ signal }) => api.report(id, signal) })
  return (
    <QueryState query={query} label="report" loading={<LoadingBlock label="report" />}>
      {(r) => <ReportBody r={r} />}
    </QueryState>
  )
}

function ReportBody({ r }: { r: Report }) {
  const p = r.payload
  const devs = p.developments ?? []
  const storyNumbers = new Set(devs.map((d) => d.index))
  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-xl font-semibold">Daily brief · {formatDate(`${r.report_date}T12:00:00Z`)}</h2>
        <p className="text-sm text-muted-foreground">
          {formatNumber(r.article_count)} articles · generated {formatDateTime(r.generated_at)}
        </p>
      </div>

      <Card className={r.summary ? 'border-primary/30' : ''}>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="flex items-center gap-2 text-base">
            <Bot className="size-4 text-primary" aria-hidden="true" /> Overview
          </CardTitle>
          {r.summary && <MethodBadge method="llm" modelVersion={r.model_version} />}
        </CardHeader>
        <CardContent className="space-y-3">
          {r.summary ? (
            <>
              <CitedText text={r.summary} valid={storyNumbers} />
              {p.ai_developments && p.ai_developments.length > 0 && (
                <ul className="list-disc space-y-1 pl-5 text-sm">
                  {p.ai_developments.map((line, i) => (
                    <li key={i}>
                      <CitedText text={line} valid={storyNumbers} />
                    </li>
                  ))}
                </ul>
              )}
              <p className="flex gap-1.5 text-xs text-muted-foreground">
                <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                Written by {modelName(r.model_version)} using only the stories below; each [n] refers to a story. It was kept only because all its
                citations matched real stories. AI text can still contain errors.
              </p>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">
              No AI overview for this day: the model was unavailable or its answer did not cite the stories correctly, so it was not published. The
              rule-based sections below are complete.
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <div>
            <CardTitle className="text-base">Key stories</CardTitle>
            <CardDescription>Ranked by monitored-keyword relevance, at most two per category</CardDescription>
          </div>
          <RuleBadge>Rule-selected</RuleBadge>
        </CardHeader>
        <CardContent>
          {devs.length ? (
            <ol className="space-y-4">
              {devs.map((d) => (
                <li key={d.index} id={`story-${d.index}`} className="flex gap-3 scroll-mt-20">
                  <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold" aria-hidden="true">
                    {d.index}
                  </span>
                  <div className="min-w-0">
                    <Link to={`/articles/${d.article_id}`} className="font-medium hover:text-primary hover:underline [overflow-wrap:anywhere]">
                      <span className="sr-only">Story {d.index}: </span>
                      {d.title}
                    </Link>
                    {d.summary && <p className="mt-1 text-sm text-foreground/80 [overflow-wrap:anywhere]">{d.summary}</p>}
                    <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
                      <span>{d.source}</span>
                      {d.category && <CategoryBadge category={d.category} />}
                      {d.summary_method && <MethodBadge method={d.summary_method} />}
                      <a href={d.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                        Original <ExternalLink className="size-3" aria-hidden="true" />
                        <span className="sr-only">(opens in a new tab)</span>
                      </a>
                    </div>
                  </div>
                </li>
              ))}
            </ol>
          ) : (
            <p className="text-sm text-muted-foreground">No stories.</p>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-6 md:grid-cols-3">
        <MiniCard title="Sources">
          <BarList items={p.sources ?? []} />
        </MiniCard>
        <MiniCard title="Categories">
          <BarList items={p.categories ?? []} format={categoryLabel} />
        </MiniCard>
        <MiniCard title="Monitored keywords">
          <BarList items={p.keywords ?? []} emptyText="No keyword mentions." />
        </MiniCard>
      </div>
      {p.ai_keywords && p.ai_keywords.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-medium">Recurring AI keywords</h3>
          <div className="flex flex-wrap gap-1.5">
            {p.ai_keywords.map((k) => (
              <Badge key={k.name} variant="outline">
                {k.name} · {k.count}
              </Badge>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function MiniCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-sm">{title}</CardTitle>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

/** Turns "[2]" / "[1, 3]" citations into links to the numbered stories. */
export function CitedText({ text, valid, hrefFor }: { text: string; valid: Set<number>; hrefFor?: (n: number) => string }) {
  const parts = text.split(/(\[\d+(?:\s*,\s*\d+)*\])/g)
  return (
    <span className="leading-relaxed">
      {parts.map((part, i) => {
        const m = part.match(/^\[(.+)\]$/)
        if (!m) return <span key={i}>{part}</span>
        const nums = m[1].split(',').map((n) => Number(n.trim()))
        return (
          <sup key={i} className="mx-0.5 whitespace-nowrap">
            [
            {nums.map((n, j) => (
              <span key={n}>
                {j > 0 && ','}
                {valid.has(n) ? (
                  <a href={hrefFor ? hrefFor(n) : `#story-${n}`} className="font-medium text-primary hover:underline" aria-label={`source ${n}`}>
                    {n}
                  </a>
                ) : (
                  n
                )}
              </span>
            ))}
            ]
          </sup>
        )
      })}
    </span>
  )
}
