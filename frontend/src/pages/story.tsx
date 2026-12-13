import { useQuery, type UseQueryResult } from '@tanstack/react-query'
import { Bot, ExternalLink, Info, TriangleAlert } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router'

import { MethodBadge, RuleBadge } from '@/components/badges'
import { BarList, ChartCard, VolumeChart } from '@/components/charts'
import { PageHeader } from '@/components/layout'
import { ErrorBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { coverageLine, StoryStatusBadge } from '@/components/story'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { api, ApiError } from '@/lib/api'
import { categoryLabel, formatDateTime, formatDay, formatNumber, formatTime, modelName } from '@/lib/format'
import { getLang, t } from '@/lib/i18n'
import { byPublisher, contentFor, groupByDay, storyTitle } from '@/lib/stories'
import type { StoryAnalysis, StoryContent, StoryListItem, StoryTimeline, StoryTimelineEntry } from '@/lib/types'
import { CitedText } from '@/pages/reports'

const TIMELINE_PREVIEW = 30
const langAttr = (l: string) => (l === 'ka' || l === 'en' ? l : undefined)
const sourceHref = (n: number) => `#src-${n}`

export function StoryPage() {
  const id = Number(useParams().id)
  const valid = Number.isInteger(id) && id > 0
  const story = useQuery({ queryKey: ['story', id], queryFn: ({ signal }) => api.story(id, signal), enabled: valid })
  if (!valid) return <ErrorBlock error={new ApiError(404, 'not_found', t('This story does not exist.'))} label={t('story')} />
  return (
    <QueryState query={story} label={t('story')} loading={<LoadingBlock label={t('story')} rows={4} />}>
      {(s) => <StoryView key={s.id} story={s} />}
    </QueryState>
  )
}

function StoryView({ story }: { story: StoryListItem }) {
  const lang = getLang()
  const title = storyTitle(story, lang)
  const timeline = useQuery({ queryKey: ['story-timeline', story.id], queryFn: ({ signal }) => api.storyTimeline(story.id, signal) })
  // The list item says whether a completed analysis exists; ask for it only then.
  const analysis = useQuery({
    queryKey: ['story-analysis', story.id],
    queryFn: ({ signal }) => api.storyAnalysis(story.id, signal),
    enabled: story.ai !== null,
  })
  const facts = [
    { label: t('Articles'), value: formatNumber(story.article_count) },
    { label: t('Publishers'), value: formatNumber(story.source_count) },
    { label: t('First report'), value: formatDateTime(story.first_published_at) },
    { label: t('Latest report'), value: formatDateTime(story.last_published_at) },
  ]
  return (
    <>
      <PageHeader
        title={title.text}
        description={
          <>
            {coverageLine(story.article_count, story.source_count)}
            {story.category ? `. ${categoryLabel(story.category)}` : ''}
          </>
        }
        actions={<StoryStatusBadge status={story.status} />}
      />
      <dl className="mb-8 grid grid-cols-2 rounded-xl border bg-card sm:grid-cols-4 sm:divide-x">
        {facts.map((f) => (
          <div key={f.label} className="px-5 py-3.5">
            <dt className="text-xs font-medium text-text-secondary">{f.label}</dt>
            <dd className="mt-0.5 text-base font-semibold text-foreground tabular-nums">{f.value}</dd>
          </div>
        ))}
      </dl>

      <div className="grid gap-8 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-10">
          <AnalysisSection story={story} query={analysis} />
          <QueryState query={timeline} label={t('timeline')} loading={<LoadingBlock label={t('timeline')} rows={4} />}>
            {(tl) => (
              <>
                <ComparisonSection timeline={tl} analysis={analysis.data} />
                <TimelineSection timeline={tl} />
              </>
            )}
          </QueryState>
        </div>
        <aside className="min-w-0 space-y-6" aria-label={t('Coverage analytics')}>
          {timeline.data && <CoverageCharts timeline={timeline.data} />}
          <Card>
            <CardHeader>
              <CardTitle className="text-subsection">{t('How this story was formed')}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm leading-relaxed text-body">
              <RuleBadge>{t('Rule-based grouping')}</RuleBadge>
              <p>
                {t(
                  'Articles are grouped by fixed rules: how close their headlines are in meaning (a multilingual embedding model), shared names and words, and publication time. No text is generated at this step.',
                )}
              </p>
              <p className="text-text-secondary">
                {t('The rules can occasionally split one event in two or join two related events.')}
              </p>
            </CardContent>
          </Card>
        </aside>
      </div>
    </>
  )
}

// ---------------------------------------------------------------- AI analysis

function AnalysisSection({ story, query }: { story: StoryListItem; query: UseQueryResult<StoryAnalysis> }) {
  if (story.ai === null) return <NoAnalysis story={story} />
  if (query.isPending) {
    return (
      <section aria-labelledby="analysis-heading" aria-busy="true" className="rounded-xl border p-6">
        <h2 id="analysis-heading" className="text-section">
          {t('AI analysis')}
        </h2>
        <span className="sr-only" role="status">
          {t('Loading: {label}…', { label: t('AI analysis') })}
        </span>
        <div className="mt-4 space-y-2.5">
          <Skeleton className="h-4 w-full" />
          <Skeleton className="h-4 w-11/12" />
          <Skeleton className="h-4 w-4/5" />
        </div>
      </section>
    )
  }
  if (query.isError) {
    if (query.error instanceof ApiError && query.error.status === 404) return <NoAnalysis story={story} />
    return <ErrorBlock error={query.error} onRetry={() => query.refetch()} label={t('AI analysis')} />
  }
  const picked = contentFor(query.data, getLang())
  if (!picked) return <NoAnalysis story={story} />
  return <AnalysisBody analysis={query.data} content={picked.content} lang={picked.lang} fallback={picked.fallback} />
}

function NoAnalysis({ story }: { story: StoryListItem }) {
  return (
    <section aria-labelledby="analysis-heading" className="rounded-xl border border-dashed p-6">
      <h2 id="analysis-heading" className="flex items-center gap-2 text-section">
        <Bot className="size-5 text-ai" aria-hidden="true" /> {t('AI analysis')}
      </h2>
      <p className="mt-2 max-w-[68ch] text-sm leading-relaxed text-text-secondary">
        {story.source_count < 2
          ? t('An AI analysis is written only for stories covered by two or more publishers. The timeline and coverage below are complete.')
          : t('No AI analysis has been written for this story yet. It is generated during a scheduled run; the timeline and coverage comparison below are complete.')}
      </p>
    </section>
  )
}

function AnalysisBody({
  analysis,
  content,
  lang,
  fallback,
}: {
  analysis: StoryAnalysis
  content: StoryContent
  lang: 'ka' | 'en'
  fallback: boolean
}) {
  const valid = new Set(analysis.sources.map((s) => s.n))
  const cite = (text: string) => <CitedText text={text} valid={valid} hrefFor={sourceHref} />
  const model = modelName(analysis.model_version)
  return (
    <section aria-labelledby="analysis-heading" className="rounded-xl border border-ai/15 bg-ai-bg/50 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="analysis-heading" className="text-section">
          {t('AI analysis')}
        </h2>
        <MethodBadge method="llm" modelVersion={analysis.model_version} />
      </div>
      {fallback && (
        <p className="mt-3 rounded-md bg-card px-3 py-2 text-xs text-text-secondary">
          {lang === 'en'
            ? t('No Georgian analysis passed the checks for this story, so the English one is shown.')
            : t('No English analysis passed the checks for this story, so the Georgian one is shown.')}
        </p>
      )}
      {analysis.analysed_article_count < analysis.current_article_count && (
        <p className="mt-3 rounded-md bg-card px-3 py-2 text-xs text-text-secondary">
          {t('Written from {a} of the {b} articles now in this story. It is rewritten when coverage changes.', {
            a: analysis.analysed_article_count,
            b: analysis.current_article_count,
          })}
        </p>
      )}

      <div lang={lang}>
        <p className="mt-4 max-w-[72ch] text-reading text-body">{cite(content.overview)}</p>

        {content.latest_development && (
          <div className="mt-6 max-w-[72ch] rounded-lg border border-ai/15 bg-card px-4 py-3">
            <h3 className="text-sm font-semibold text-foreground">{t('Latest development')}</h3>
            <p className="mt-1 text-[0.9375rem] leading-relaxed text-body">{cite(content.latest_development)}</p>
          </div>
        )}

        <AnalysisList title={t('Key developments')} items={content.key_developments} render={cite} />
        <AnalysisList title={t('Key facts')} items={content.key_facts} render={cite} />
        <AnalysisList title={t('Not yet confirmed')} items={content.uncertain} render={cite} muted />

        {content.main_topics.length > 0 && (
          <div className="mt-6 border-t border-ai/15 pt-5">
            <h3 className="text-sm font-semibold text-foreground">{t('Main topics')}</h3>
            <ul className="mt-2.5 flex flex-wrap gap-1.5">
              {content.main_topics.map((topic) => (
                <li key={topic}>
                  <Badge variant="ai">{topic}</Badge>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>

      <div className="mt-6 border-t border-ai/15 pt-5">
        <h3 className="text-sm font-semibold text-foreground">{t('Sources')}</h3>
        <ol className="mt-3 space-y-2.5">
          {analysis.sources.map((s) => (
            <li key={s.n} id={`src-${s.n}`} className="flex scroll-mt-20 gap-3 rounded-md text-sm target:bg-card target:ring-2 target:ring-ai/30">
              <span className="mt-0.5 w-6 shrink-0 text-right text-xs font-semibold text-text-secondary tabular-nums">[{s.n}]</span>
              <div className="min-w-0">
                <p className="text-meta">
                  <span className="font-medium text-text-secondary">{s.publisher_name}</span>{' '}
                  <time dateTime={s.published_at}>{formatDateTime(s.published_at)}</time>
                </p>
                <Link to={`/articles/${s.article_id}`} className="font-medium [overflow-wrap:anywhere] hover:text-primary hover:underline">
                  {s.title}
                </Link>
              </div>
            </li>
          ))}
        </ol>
      </div>

      <p className="mt-6 flex gap-1.5 text-meta">
        <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
        <span>
          {t('Written by AI ({model}) only from the numbered articles; each [n] links to its source. AI text can contain errors.', { model })}{' '}
          {analysis.claims_dropped > 0 &&
            t('{n} statements that could not be matched to the sources were removed.', { n: analysis.claims_dropped })}
        </span>
      </p>
    </section>
  )
}

function AnalysisList({
  title,
  items,
  render,
  muted = false,
}: {
  title: string
  items: string[]
  render: (text: string) => ReactNode
  muted?: boolean
}) {
  if (!items.length) return null
  return (
    <div className="mt-6 border-t border-ai/15 pt-5">
      <h3 className="text-sm font-semibold text-foreground">{title}</h3>
      <ul className="mt-3 max-w-[72ch] space-y-2.5">
        {items.map((line, i) => (
          <li key={i} className={`flex gap-3 text-[0.9375rem] leading-relaxed ${muted ? 'text-text-secondary' : 'text-body'}`}>
            <span className="mt-[0.6em] size-1.5 shrink-0 rounded-full bg-ai/60" aria-hidden="true" />
            <span className="min-w-0 [overflow-wrap:anywhere]">{render(line)}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}

// ---------------------------------------------------------------- source comparison

function ComparisonSection({ timeline, analysis }: { timeline: StoryTimeline; analysis?: StoryAnalysis }) {
  const groups = byPublisher(timeline.entries)
  const picked = analysis ? contentFor(analysis, getLang()) : null
  const valid = new Set(analysis?.sources.map((s) => s.n) ?? [])
  const cite = (text: string) => <CitedText text={text} valid={valid} hrefFor={sourceHref} />
  const differences = picked?.content.coverage_differences ?? []
  const conflicts = picked?.content.conflicts ?? []
  return (
    <section aria-labelledby="comparison-heading">
      <div className="border-b pb-3">
        <h2 id="comparison-heading" className="text-section">
          {t('How publishers covered it')}
        </h2>
        <p className="mt-0.5 text-meta">{t('Each publisher’s headlines, earliest reporter first. Language editions of one outlet are counted as one publisher.')}</p>
      </div>
      {groups.length < 2 && <p className="mt-4 text-sm text-text-secondary">{t('Only one publisher has covered this story so far.')}</p>}
      <ul className="mt-4 grid gap-4 md:grid-cols-2">
        {groups.map((g, i) => (
          <li key={g.publisher} className="flex min-w-0 flex-col rounded-xl border bg-card p-4">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
              <h3 className="text-subsection">{g.name}</h3>
              <span className="text-xs font-medium text-text-secondary tabular-nums">
                {t('{n} articles', { n: g.entries.length })}
              </span>
            </div>
            <p className="mt-1 text-meta">
              {i === 0 && groups.length > 1 ? t('First to report, {time}', { time: formatDateTime(g.first) }) : t('First article {time}', { time: formatDateTime(g.first) })}
              {g.languages.length > 1 && ` ${t('(Georgian and English editions)')}`}
            </p>
            <ul className="mt-3 space-y-2 border-t pt-3">
              {g.entries.slice(-4).reverse().map((e) => (
                <li key={e.article_id} className="text-sm leading-snug">
                  <time dateTime={e.published_at} className="mr-1.5 text-xs text-text-secondary tabular-nums">
                    {formatTime(e.published_at)}
                  </time>
                  <Link to={`/articles/${e.article_id}`} lang={langAttr(e.language)} className="font-medium [overflow-wrap:anywhere] hover:text-primary hover:underline">
                    {e.title}
                  </Link>
                </li>
              ))}
            </ul>
            {g.entries.length > 4 && (
              <p className="mt-2 text-meta">{t('{n} earlier articles are in the timeline below.', { n: g.entries.length - 4 })}</p>
            )}
          </li>
        ))}
      </ul>

      {differences.length > 0 && (
        <div className="mt-6 rounded-xl border border-ai/15 bg-ai-bg/50 p-5" lang={picked?.lang}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-subsection">{t('Differences in coverage')}</h3>
            <MethodBadge method="llm" modelVersion={analysis?.model_version} />
          </div>
          <dl className="mt-3 space-y-3">
            {differences.map((d, i) => (
              <div key={i} className="max-w-[72ch]">
                <dt className="text-sm font-semibold text-foreground">{d.aspect}</dt>
                <dd className="mt-0.5 text-[0.9375rem] leading-relaxed text-body">{cite(d.detail)}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-4 text-meta">{t('Differences in what each publisher reported, as described by AI. It does not judge which publisher is right.')}</p>
        </div>
      )}

      {conflicts.length > 0 && (
        <div role="note" className="mt-4 rounded-xl border border-warning/25 bg-warning-bg p-5" lang={picked?.lang}>
          <h3 className="flex items-center gap-2 text-subsection text-warning">
            <TriangleAlert className="size-4" aria-hidden="true" /> {t('Conflicting reports')}
          </h3>
          <ul className="mt-2.5 max-w-[72ch] space-y-2">
            {conflicts.map((c, i) => (
              <li key={i} className="text-[0.9375rem] leading-relaxed text-body">
                {cite(c)}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-meta">{t('Publishers state facts that do not agree, as identified by AI. Check the original articles.')}</p>
        </div>
      )}
    </section>
  )
}

// ---------------------------------------------------------------- timeline

function TimelineSection({ timeline }: { timeline: StoryTimeline }) {
  const [all, setAll] = useState(false)
  const total = timeline.entries.length
  const shown = all ? timeline.entries : [...timeline.entries].sort((a, b) => a.published_at.localeCompare(b.published_at)).slice(0, TIMELINE_PREVIEW)
  const days = groupByDay(shown)
  const firstId = days[0]?.entries[0]?.article_id
  return (
    <section aria-labelledby="timeline-heading">
      <div className="flex flex-wrap items-end justify-between gap-2 border-b pb-3">
        <div>
          <h2 id="timeline-heading" className="text-section">
            {t('Coverage timeline')}
          </h2>
          <p className="mt-0.5 text-meta">{t('Every article in this story, oldest first (Tbilisi time).')}</p>
        </div>
      </div>
      <ol className="mt-2">
        {days.map((d) => (
          <li key={d.day} className="pt-4">
            <h3 className="flex items-baseline gap-2 text-sm font-semibold text-foreground">
              {formatDay(d.day)}
              <span className="text-xs font-normal text-text-secondary tabular-nums">{t('{n} articles', { n: d.entries.length })}</span>
            </h3>
            <ol className="mt-2 border-l border-border pl-5">
              {d.entries.map((e) => (
                <TimelineEntry key={e.article_id} entry={e} first={e.article_id === firstId} />
              ))}
            </ol>
          </li>
        ))}
      </ol>
      {total > TIMELINE_PREVIEW && (
        <Button variant="outline" size="sm" className="mt-4" onClick={() => setAll((v) => !v)} aria-expanded={all}>
          {all ? t('Show the first {n} articles', { n: TIMELINE_PREVIEW }) : t('Show all {n} articles', { n: total })}
        </Button>
      )}
    </section>
  )
}

function TimelineEntry({ entry: e, first }: { entry: StoryTimelineEntry; first: boolean }) {
  return (
    <li className="relative py-2.5">
      <span
        className={`absolute top-[1.05rem] -left-[1.5625rem] size-2.5 rounded-full border-2 border-background ${first ? 'bg-primary' : 'bg-[var(--chart-1)]'}`}
        aria-hidden="true"
      />
      <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs text-text-secondary">
        <time dateTime={e.published_at} className="font-semibold text-foreground tabular-nums">
          {formatTime(e.published_at)}
        </time>
        <span className="font-medium">{e.publisher_name}</span>
        <span className="rounded border px-1 text-[0.6875rem] uppercase">{e.language}</span>
        {first && <span className="font-medium text-primary">{t('First report')}</span>}
      </div>
      <div className="mt-0.5 flex items-start justify-between gap-3">
        <Link to={`/articles/${e.article_id}`} lang={langAttr(e.language)} className="min-w-0 text-[0.9375rem] leading-snug font-medium [overflow-wrap:anywhere] hover:text-primary hover:underline">
          {e.title}
        </Link>
        <a
          href={e.url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex shrink-0 items-center gap-1 pt-0.5 text-xs font-medium text-link hover:underline"
        >
          {t('Original')}
          <ExternalLink className="size-3" aria-hidden="true" />
          <span className="sr-only">
            {t('Read at {source}', { source: e.source.name })} {t('(opens in a new tab)')}
          </span>
        </a>
      </div>
    </li>
  )
}

// ---------------------------------------------------------------- analytics

function CoverageCharts({ timeline }: { timeline: StoryTimeline }) {
  const days = timeline.per_day
  const publishers = timeline.publishers.map((p) => ({ name: p.name, count: p.article_count }))
  return (
    <>
      <ChartCard
        title={t('Articles per day')}
        description={t('Tbilisi time')}
        table={{ columns: [t('Day'), t('Articles')], rows: days.map((d) => [formatDay(d.day), d.count]) }}
      >
        {days.length >= 3 ? (
          <VolumeChart data={days} height={160} />
        ) : (
          <BarList items={days.map((d) => ({ name: formatDay(d.day), count: d.count }))} />
        )}
      </ChartCard>
      <ChartCard
        title={t('Articles by publisher')}
        table={{ columns: [t('Publisher'), t('Articles')], rows: publishers.map((p) => [p.name, p.count]) }}
      >
        <BarList items={publishers} />
      </ChartCard>
      <CardDescription className="px-1">{t('Counts are computed by rules, not by AI.')}</CardDescription>
    </>
  )
}
