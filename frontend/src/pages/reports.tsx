import { useQuery } from '@tanstack/react-query'
import { CalendarDays, ChevronLeft, ChevronRight, ExternalLink, Info } from 'lucide-react'
import { Link, useNavigate, useParams } from 'react-router'

import { CategoryBadge, MethodBadge, RuleBadge, SummaryLabel } from '@/components/badges'
import { BarList, SentimentBar } from '@/components/charts'
import { PageHeader } from '@/components/layout'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api } from '@/lib/api'
import { categoryLabel, formatDate, formatDateTime, formatNumber, modelName, sentimentLabel } from '@/lib/format'
import { getLang, t, tData } from '@/lib/i18n'
import type { NameCount, Report, ReportListItem } from '@/lib/types'

export function ReportsPage() {
  const { id } = useParams()
  const list = useQuery({ queryKey: ['reports'], queryFn: ({ signal }) => api.reports(1, signal) })
  const selectedId = id ? Number(id) : list.data?.items[0]?.id
  return (
    <>
      <PageHeader
        title={t('AI Reports')}
        description={t(
          'A daily brief of the most important stories, with an AI summary that links every claim to its story.',
        )}
      />
      <QueryState
        query={list}
        label={t('reports')}
        loading={<LoadingBlock label={t('reports')} />}
        isEmpty={(d) => d.items.length === 0}
        empty={<EmptyBlock title={t('No reports yet')}>{t('The first report is created after the first full day of collection.')}</EmptyBlock>}
      >
        {(d) => (selectedId ? <ReportView id={selectedId} picker={<ReportPicker items={d.items} selectedId={selectedId} />} /> : null)}
      </QueryState>
    </>
  )
}

/** Date select plus older/newer buttons; the list arrives newest first. */
function ReportPicker({ items, selectedId }: { items: ReportListItem[]; selectedId: number }) {
  const navigate = useNavigate()
  const i = items.findIndex((r) => r.id === selectedId)
  const newer = i > 0 ? items[i - 1] : undefined
  const older = i >= 0 && i < items.length - 1 ? items[i + 1] : undefined
  const day = (r: ReportListItem) => formatDate(`${r.report_date}T12:00:00Z`)
  return (
    <div className="flex items-center gap-1.5">
      <Button
        variant="outline"
        size="icon"
        disabled={!older}
        onClick={() => older && navigate(`/reports/${older.id}`)}
        aria-label={older ? t('Older report: {day}', { day: day(older) }) : t('No older report')}
      >
        <ChevronLeft aria-hidden="true" />
      </Button>
      <Select value={String(selectedId)} onValueChange={(v) => navigate(`/reports/${v}`)}>
        <SelectTrigger className="w-44 bg-card" aria-label={t('Report date')}>
          <CalendarDays aria-hidden="true" />
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          {items.map((r) => (
            <SelectItem key={r.id} value={String(r.id)}>
              {day(r)}
            </SelectItem>
          ))}
        </SelectContent>
      </Select>
      <Button
        variant="outline"
        size="icon"
        disabled={!newer}
        onClick={() => newer && navigate(`/reports/${newer.id}`)}
        aria-label={newer ? t('Newer report: {day}', { day: day(newer) }) : t('No newer report')}
      >
        <ChevronRight aria-hidden="true" />
      </Button>
    </div>
  )
}

function ReportView({ id, picker }: { id: number; picker: React.ReactNode }) {
  const query = useQuery({ queryKey: ['report', id], queryFn: ({ signal }) => api.report(id, signal) })
  return (
    <QueryState query={query} label={t('report')} loading={<LoadingBlock label={t('report')} />}>
      {(r) => <ReportBody r={r} picker={picker} />}
    </QueryState>
  )
}

function ReportBody({ r, picker }: { r: Report; picker: React.ReactNode }) {
  const p = r.payload
  const devs = p.developments ?? []
  const storyNumbers = new Set(devs.map((d) => d.index))
  // The Georgian overview exists only when it was grounded like the English one.
  const georgian = getLang() === 'ka' && p.ka ? p.ka : null
  const overview = georgian?.overview ?? r.summary
  const bullets = georgian?.developments ?? p.ai_developments ?? []
  const overviewLang = georgian ? 'ka' : 'en'
  const facts = [
    { label: t('Articles'), value: r.article_count },
    { label: t('Key stories'), value: devs.length },
    { label: t('Sources'), value: (p.sources ?? []).length },
    { label: t('Categories'), value: (p.categories ?? []).length },
  ]
  return (
    <div className="space-y-8">
      <header className="space-y-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="min-w-0">
            <h2 className="text-section">{t('Daily brief, {day}', { day: formatDate(`${r.report_date}T12:00:00Z`) })}</h2>
            <p className="mt-1 text-meta">{t('Generated {time}', { time: formatDateTime(r.generated_at) })}</p>
          </div>
          {picker}
        </div>
        <dl className="grid grid-cols-2 divide-border rounded-xl border bg-card sm:grid-cols-4 sm:divide-x">
          {facts.map((f) => (
            <div key={f.label} className="px-5 py-3.5">
              <dt className="text-xs font-medium text-text-secondary">{f.label}</dt>
              <dd className="mt-0.5 text-xl font-semibold text-foreground tabular-nums">{formatNumber(f.value)}</dd>
            </div>
          ))}
        </dl>
      </header>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-8">
          <section aria-labelledby="exec-heading" className={overview ? 'rounded-xl border border-ai/15 bg-ai-bg/50 p-6' : 'rounded-xl border bg-card p-6'}>
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 id="exec-heading" className="text-subsection">
                {t('Executive summary')}
              </h3>
              {overview && <MethodBadge method="llm" modelVersion={r.model_version} />}
            </div>
            {overview ? (
              <>
                {getLang() === 'ka' && !georgian && (
                  <p className="mt-3 rounded-md bg-card px-3 py-2 text-xs text-text-secondary">
                    {t('No Georgian overview was produced for this day, so the English one is shown.')}
                  </p>
                )}
                <p lang={overviewLang} className="mt-3 max-w-[72ch] text-reading text-body">
                  <CitedText text={overview} valid={storyNumbers} />
                </p>
                {bullets.length > 0 && (
                  <div className="mt-6 border-t border-ai/15 pt-5">
                    <h4 className="text-sm font-semibold text-foreground">{t('Key takeaways')}</h4>
                    <ul className="mt-3 max-w-[72ch] space-y-2.5" lang={overviewLang}>
                      {bullets.map((line, i) => (
                        <li key={i} className="flex gap-3 text-[0.9375rem] leading-relaxed text-body">
                          <span className="mt-[0.6em] size-1.5 shrink-0 rounded-full bg-ai/60" aria-hidden="true" />
                          <span>
                            <CitedText text={line} valid={storyNumbers} />
                          </span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                <p className="mt-6 flex gap-1.5 text-meta">
                  <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                  {t(
                    'Written by AI ({model}) only from the stories below; each [n] links to its story. AI text can contain errors.',
                    { model: modelName(r.model_version) },
                  )}
                </p>
              </>
            ) : (
              <p className="mt-3 text-sm text-text-secondary">
                {t(
                  'There is no AI summary for this day. The key stories and statistics are complete.',
                )}
              </p>
            )}
          </section>

          <section aria-labelledby="stories-heading">
            <div className="flex flex-wrap items-end justify-between gap-2 border-b pb-3">
              <div>
                <h3 id="stories-heading" className="text-subsection">
                  {t('Key stories')}
                </h3>
                <p className="mt-0.5 text-meta">{t('Ranked by monitored-keyword relevance, at most two per category')}</p>
              </div>
              <RuleBadge>{t('Rule-selected')}</RuleBadge>
            </div>
            {devs.length ? (
              <ol className="divide-y">
                {devs.map((d) => (
                  <li key={d.index} id={`story-${d.index}`} className="flex scroll-mt-20 gap-4 py-4 target:bg-accent/60">
                    <span
                      className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md border bg-card text-xs font-semibold text-text-secondary tabular-nums"
                      aria-hidden="true"
                    >
                      {d.index}
                    </span>
                    <div className="min-w-0 flex-1">
                      <p className="text-meta">
                        <span className="font-medium text-text-secondary">{d.source}</span>
                      </p>
                      <Link to={`/articles/${d.article_id}`} className="mt-0.5 block text-headline hover:text-primary [overflow-wrap:anywhere]">
                        <span className="sr-only">{t('Story {n}:', { n: d.index })} </span>
                        {d.title}
                      </Link>
                      {d.summary && (
                        <div className="mt-1.5">
                          {d.summary_method && <SummaryLabel method={d.summary_method} modelVersion={r.model_version} />}
                          <p className="mt-0.5 line-clamp-2 text-sm leading-relaxed text-body [overflow-wrap:anywhere]">{d.summary}</p>
                        </div>
                      )}
                      <div className="mt-2.5 flex flex-wrap items-center gap-2">
                        {d.category && <CategoryBadge category={d.category} />}
                        <a href={d.url} target="_blank" rel="noopener noreferrer" className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-link hover:underline">
                          {t('Original')} <ExternalLink className="size-3" aria-hidden="true" />
                          <span className="sr-only">
                            {d.source} {t('(opens in a new tab)')}
                          </span>
                        </a>
                      </div>
                    </div>
                  </li>
                ))}
              </ol>
            ) : (
              <p className="py-4 text-sm text-text-secondary">{t('No stories.')}</p>
            )}
          </section>
        </div>

        <aside className="min-w-0" aria-labelledby="stats-heading">
          <Card className="lg:sticky lg:top-20">
            <CardHeader>
              <CardTitle id="stats-heading" className="text-subsection">
                {t('Coverage statistics')}
              </CardTitle>
              <CardDescription>{t('Counted from this day’s articles. Tone and category cover only articles whose AI analysis finished.')}</CardDescription>
            </CardHeader>
            <CardContent className="space-y-6">
              <GlanceSection title={t('Sentiment')}>
                <ReportSentiment items={p.sentiment ?? []} />
              </GlanceSection>
              <GlanceSection title={t('Categories')}>
                <BarList items={(p.categories ?? []).slice(0, 6)} format={categoryLabel} />
              </GlanceSection>
              <GlanceSection title={t('Sources')}>
                <BarList items={p.sources ?? []} />
              </GlanceSection>
              <GlanceSection title={t('Monitored keywords')}>
                <BarList items={p.keywords ?? []} format={tData} emptyText={t('No keyword mentions.')} />
              </GlanceSection>
              {p.ai_keywords && p.ai_keywords.length > 0 && (
                <GlanceSection title={t('Recurring AI keywords')}>
                  <div className="flex flex-wrap gap-1.5">
                    {p.ai_keywords.map((k) => (
                      <Badge key={k.name} variant="ai" className="gap-1">
                        {k.name} <span className="tabular-nums opacity-75">{k.count}</span>
                      </Badge>
                    ))}
                  </div>
                </GlanceSection>
              )}
            </CardContent>
          </Card>
        </aside>
      </div>
    </div>
  )
}

function GlanceSection({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="border-t pt-5 first:border-t-0 first:pt-0">
      <h3 className="mb-3 text-sm font-semibold">{title}</h3>
      {children}
    </section>
  )
}

const TONE_DOTS = [
  { tone: 'positive', color: 'var(--positive)' },
  { tone: 'neutral', color: 'var(--neutral-tone)' },
  { tone: 'negative', color: 'var(--negative)' },
] as const

function ReportSentiment({ items }: { items: NameCount[] }) {
  const counts = Object.fromEntries(items.map((i) => [i.name, i.count]))
  if (!items.some((i) => i.count > 0)) return <p className="text-sm text-muted-foreground">{t('No sentiment data.')}</p>
  return (
    <>
      <p className="mb-3 text-xs text-muted-foreground">{t('AI-estimated tone')}</p>
      <SentimentBar counts={counts} label={t('Sentiment of the stories in this report')} />
      <dl className="mt-4 space-y-1.5 text-sm">
        {TONE_DOTS.map(({ tone, color }) => (
          <div key={tone} className="flex items-center gap-2">
            <span className="size-2 shrink-0 rounded-full" style={{ background: color }} aria-hidden="true" />
            <dt className="min-w-0 flex-1 truncate text-muted-foreground">{sentimentLabel(tone)}</dt>
            <dd className="font-semibold tabular-nums">{formatNumber(counts[tone] ?? 0)}</dd>
          </div>
        ))}
      </dl>
    </>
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
          <sup key={i} className="mx-0.5 whitespace-nowrap text-[0.7em]">
            [
            {nums.map((n, j) => (
              <span key={n}>
                {j > 0 && ','}
                {valid.has(n) ? (
                  <a
                    href={hrefFor ? hrefFor(n) : `#story-${n}`}
                    className="rounded-sm px-0.5 font-semibold text-link underline decoration-link/30 underline-offset-2 hover:bg-accent hover:decoration-link"
                    aria-label={t('source {n}', { n })}
                  >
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
