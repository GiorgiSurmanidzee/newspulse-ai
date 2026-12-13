import { useQuery } from '@tanstack/react-query'
import { Activity, Bot, Newspaper, Radio, Tags, TrendingDown, TrendingUp } from 'lucide-react'
import { Link } from 'react-router'

import { ArticleRow } from '@/components/article-card'
import { RuleBadge } from '@/components/badges'
import { BarList, ChartCard, SentimentBar, SentimentLegend, VolumeChart } from '@/components/charts'
import { PageHeader } from '@/components/layout'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { StatTile, type Tone } from '@/components/stat-tile'
import { StoryListRow } from '@/components/story'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '@/lib/api'
import { categoryLabel, formatDay, formatNumber, formatRelative, sentimentLabel } from '@/lib/format'
import { t, tData } from '@/lib/i18n'
import type { Dashboard } from '@/lib/types'
import { JOB_LABEL, RunStatusBadge } from '@/pages/logs'

export function OverviewPage() {
  const query = useQuery({ queryKey: ['dashboard'], queryFn: ({ signal }) => api.dashboard(signal) })
  return (
    <>
      <PageHeader
        title={t('Overview')}
        description={t(
          'The latest from Georgian news: what was published, which topics lead and the overall tone.',
        )}
      />
      <QueryState
        query={query}
        label={t('dashboard')}
        loading={<LoadingBlock label={t('dashboard')} rows={4} />}
        isEmpty={(d) => d.total_articles === 0}
        empty={
          <EmptyBlock title={t('No articles collected yet')}>
            {t('The first scheduled collection has not finished.')}{' '}
            <Link className="underline" to="/logs">
              {t('Automation Logs')}
            </Link>
          </EmptyBlock>
        }
      >
        {(d) => <DashboardView d={d} />}
      </QueryState>
    </>
  )
}

function DashboardView({ d }: { d: Dashboard }) {
  const sentiment = Object.fromEntries(d.sentiment.map((s) => [s.name, s.count]))
  const sentimentTotal = d.sentiment.reduce((sum, s) => sum + s.count, 0)
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile
          label={t('Articles collected')}
          value={formatNumber(d.total_articles)}
          hint={t('{n} today', { n: formatNumber(d.articles_today) })}
          icon={Newspaper}
        />
        <StatTile
          label={t('AI-analysed')}
          value={formatNumber(d.analyzed_articles)}
          hint={d.total_articles ? t('{pct}% of all articles', { pct: Math.round((d.analyzed_articles / d.total_articles) * 100) }) : undefined}
          icon={Bot}
        />
        <StatTile
          label={t('Active sources')}
          value={`${d.active_sources} / ${d.total_sources}`}
          hint={t('Publishing in the last 7 days')}
          icon={Radio}
        />
        <StatTile
          label={t('Collection success')}
          value={d.collection_success_rate === null ? '—' : `${d.collection_success_rate}%`}
          hint={t('Runs in the last 7 days')}
          icon={Activity}
          {...collectionTone(d.collection_success_rate)}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ChartCard
            title={t('Coverage, last 14 days')}
            description={t('Articles published per day (Tbilisi time)')}
            table={{ columns: [t('Day'), t('Articles')], rows: d.coverage.map((c) => [formatDay(c.day), c.count]) }}
          >
            <VolumeChart data={d.coverage} />
          </ChartCard>
        </div>
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-subsection">{t('Trending keywords')}</CardTitle>
            <RuleBadge>{t('Keyword rules')}</RuleBadge>
          </CardHeader>
          <CardContent className="flex flex-1 flex-col">
            {d.trending_keywords.length ? (
              <ul className="divide-y">
                {d.trending_keywords.map((k) => (
                  <li key={k.slug} className="flex items-center justify-between gap-2 py-2">
                    <Link to={`/keywords?k=${k.slug}`} className="truncate text-sm font-medium hover:text-primary hover:underline">
                      {tData(k.term)}
                    </Link>
                    <span className="flex items-center gap-2 text-sm tabular-nums">
                      {formatNumber(k.mentions_7d)}
                      <Trend pct={k.trend_pct} current={k.mentions_7d} />
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="py-6 text-center text-sm text-muted-foreground">{t('No keyword mentions in the last 7 days.')}</p>
            )}
            <div className="mt-auto pt-4">
              <div className="flex flex-wrap items-end justify-between gap-2 border-t border-divider pt-3">
                <p className="text-meta">{t('Mentions in the last 7 days vs the 7 days before.')}</p>
                <Link to="/keywords" className="text-sm font-medium text-link hover:underline">
                  {t('All keywords')}
                </Link>
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <ChartCard
          title={t('Top sources')}
          description={t('Articles in the last 7 days')}
          table={{ columns: [t('Source'), t('Articles')], rows: d.top_sources.map((s) => [s.name, s.count]) }}
        >
          <BarList items={d.top_sources} />
        </ChartCard>
        <ChartCard
          title={t('Categories')}
          description={t('AI-assigned topic, last 7 days')}
          table={{ columns: [t('Category'), t('Articles')], rows: d.categories.map((s) => [categoryLabel(s.name), s.count]) }}
        >
          <BarList items={d.categories.slice(0, 6)} format={categoryLabel} />
        </ChartCard>
        <ChartCard
          title={t('Sentiment')}
          description={t('AI-estimated tone, last 7 days')}
          table={{ columns: [t('Tone'), t('Articles')], rows: d.sentiment.map((s) => [sentimentLabel(s.name), s.count]) }}
        >
          <SentimentBar counts={sentiment} label={t('Sentiment of articles in the last 7 days')} />
          <SentimentLegend />
          <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
            {(['positive', 'neutral', 'negative'] as const).map((tone) => (
              <div key={tone} className="rounded-md bg-muted/60 p-2">
                <dt className="text-xs text-muted-foreground">{sentimentLabel(tone)}</dt>
                <dd className="text-section tabular-nums">{formatNumber(sentiment[tone] ?? 0)}</dd>
                {sentimentTotal > 0 && (
                  <dd className="text-meta tabular-nums">{Math.round(((sentiment[tone] ?? 0) / sentimentTotal) * 100)}%</dd>
                )}
              </div>
            ))}
          </dl>
          <div className="mt-auto pt-4">
            <p className="border-t border-divider pt-3 text-meta">
              {t('Based on {n} articles with finished AI analysis.', { n: formatNumber(sentimentTotal) })}
            </p>
          </div>
        </ChartCard>
      </div>

      <TrendingStories d={d} />

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="min-w-0 lg:col-span-2" aria-labelledby="recent-heading">
          <div className="mb-3 flex items-center justify-between">
            <h2 id="recent-heading" className="text-section">
              {t('Latest articles')}
            </h2>
            <Link to="/news" className="text-sm font-medium text-primary hover:underline">
              {t('View all news')}
            </Link>
          </div>
          <Card className="py-4">
            <CardContent className="px-5">
              <ul className="divide-y">
                {d.recent_articles.slice(0, 6).map((a) => (
                  <ArticleRow key={a.id} article={a} />
                ))}
              </ul>
            </CardContent>
          </Card>
        </section>
        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="text-subsection">{t('Latest update')}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {d.latest_run ? (
              <>
                <div className="flex items-center justify-between">
                  <span>{t(JOB_LABEL[d.latest_run.job_type] ?? d.latest_run.job_type)}</span>
                  <RunStatusBadge status={d.latest_run.status} />
                </div>
                <dl className="grid grid-cols-2 gap-2">
                  <Stat label={t('Started')} value={formatRelative(d.latest_run.started_at)} />
                  <Stat label={t('New articles')} value={formatNumber(d.latest_run.articles_inserted)} />
                  <Stat label={t('Duplicates skipped')} value={formatNumber(d.latest_run.duplicates_skipped)} />
                  <Stat label={t('AI analyses')} value={formatNumber(d.latest_run.analyses_completed)} />
                </dl>
                <Link to={`/logs/${d.latest_run.id}`} className="inline-block font-medium text-primary hover:underline">
                  {t('Run details')}
                </Link>
              </>
            ) : (
              <p className="text-muted-foreground">{t('No runs recorded yet.')}</p>
            )}
            <p className="flex items-center gap-1 text-xs text-muted-foreground">
              <Tags className="size-3" aria-hidden="true" /> {t('{n} keywords monitored', { n: d.monitored_keywords })}
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

/** Stories with the most coverage in the last 24 hours (rule-based ranking). */
function TrendingStories({ d }: { d: Dashboard }) {
  const stories = d.trending_stories ?? []
  return (
    <section aria-labelledby="trending-stories-heading">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 id="trending-stories-heading" className="text-section">
            {t('Trending stories')}
          </h2>
          <RuleBadge>{t('Ranked by rules')}</RuleBadge>
        </div>
        <Link to="/stories?sort=trending" className="text-sm font-medium text-primary hover:underline">
          {t('All stories')}
        </Link>
      </div>
      <Card className="py-4">
        <CardContent className="px-5">
          {stories.length ? (
            <ul className="grid gap-3 md:grid-cols-2">
              {stories.map((s) => (
                <StoryListRow key={s.id} story={s} className="min-w-0 rounded-lg border px-4 py-3" />
              ))}
            </ul>
          ) : (
            <p className="py-4 text-center text-sm text-muted-foreground">
              {t('No story has new coverage from several articles in the last 24 hours.')}
            </p>
          )}
          <p className="mt-3 border-t border-divider pt-3 text-meta">
            {t('Events covered by several articles in the last 24 hours; more publishers rank higher.')}
          </p>
        </CardContent>
      </Card>
    </section>
  )
}

/** Status from the real success rate; no rate means no claim. */
function collectionTone(rate: number | null): { tone?: Tone; toneLabel?: string } {
  if (rate === null) return {}
  if (rate >= 95) return { tone: 'success', toneLabel: t('Healthy') }
  if (rate >= 70) return { tone: 'warning', toneLabel: t('Some runs failed') }
  return { tone: 'error', toneLabel: t('Failing') }
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums">{value}</dd>
    </div>
  )
}

export function Trend({ pct, current }: { pct: number | null; current?: number }) {
  if (pct === null && current === 0) return <span className="text-xs text-muted-foreground">—</span>
  if (pct === null) return <Badge variant="outline">{t('new')}</Badge>
  if (pct === 0) return <span className="text-xs text-muted-foreground">0%</span>
  const up = pct > 0
  const Icon = up ? TrendingUp : TrendingDown
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-medium ${up ? 'text-positive-ink' : 'text-negative-ink'}`}>
      <Icon className="size-3" aria-hidden="true" />
      {up ? '+' : ''}
      {Math.round(pct)}%<span className="sr-only">{up ? t(' increase') : t(' decrease')}</span>
    </span>
  )
}
