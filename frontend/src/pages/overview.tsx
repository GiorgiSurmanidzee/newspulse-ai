import { useQuery } from '@tanstack/react-query'
import { Activity, Bot, Newspaper, Radio, Tags, TrendingDown, TrendingUp } from 'lucide-react'
import { Link } from 'react-router'

import { ArticleCard } from '@/components/article-card'
import { RuleBadge } from '@/components/badges'
import { BarList, ChartCard, SentimentBar, SentimentLegend, VolumeChart } from '@/components/charts'
import { PageHeader } from '@/components/layout'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { StatTile } from '@/components/stat-tile'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '@/lib/api'
import { categoryLabel, formatDay, formatNumber, formatRelative } from '@/lib/format'
import type { Dashboard } from '@/lib/types'
import { RunStatusBadge } from '@/pages/logs'

export function OverviewPage() {
  const query = useQuery({ queryKey: ['dashboard'], queryFn: ({ signal }) => api.dashboard(signal) })
  return (
    <>
      <PageHeader
        title="Overview"
        description="What Georgian business and news media published recently, collected every two hours from public sources and analysed with open AI models."
      />
      <QueryState
        query={query}
        label="dashboard"
        loading={<LoadingBlock label="dashboard" rows={4} />}
        isEmpty={(d) => d.total_articles === 0}
        empty={
          <EmptyBlock title="No articles collected yet">
            The first scheduled collection has not finished. Check <Link className="underline" to="/logs">Automation Logs</Link>.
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
  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Articles collected" value={formatNumber(d.total_articles)} hint={`${formatNumber(d.articles_today)} today`} icon={Newspaper} />
        <StatTile
          label="AI-analysed"
          value={formatNumber(d.analyzed_articles)}
          hint={d.total_articles ? `${Math.round((d.analyzed_articles / d.total_articles) * 100)}% of all articles` : undefined}
          icon={Bot}
        />
        <StatTile label="Active sources" value={`${d.active_sources} / ${d.total_sources}`} hint="Publishing in the last 7 days" icon={Radio} />
        <StatTile
          label="Collection success"
          value={d.collection_success_rate === null ? '—' : `${d.collection_success_rate}%`}
          hint="Last 7 days of runs"
          icon={Activity}
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ChartCard
            title="Coverage, last 14 days"
            description="Articles published per day (Tbilisi time)"
            table={{ columns: ['Day', 'Articles'], rows: d.coverage.map((c) => [formatDay(c.day), c.count]) }}
          >
            <VolumeChart data={d.coverage} />
          </ChartCard>
        </div>
        <Card>
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">Trending keywords</CardTitle>
            <RuleBadge>Keyword rules</RuleBadge>
          </CardHeader>
          <CardContent>
            {d.trending_keywords.length ? (
              <ul className="divide-y">
                {d.trending_keywords.map((k) => (
                  <li key={k.slug} className="flex items-center justify-between gap-2 py-2">
                    <Link to={`/keywords?k=${k.slug}`} className="truncate text-sm font-medium hover:text-primary hover:underline">
                      {k.term}
                    </Link>
                    <span className="flex items-center gap-2 text-sm tabular-nums">
                      {formatNumber(k.mentions_7d)}
                      <Trend pct={k.trend_pct} />
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="py-6 text-center text-sm text-muted-foreground">No keyword mentions in the last 7 days.</p>
            )}
            <p className="mt-2 text-xs text-muted-foreground">Mentions in the last 7 days vs the 7 days before.</p>
          </CardContent>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <ChartCard
          title="Top sources"
          description="Articles in the last 7 days"
          table={{ columns: ['Source', 'Articles'], rows: d.top_sources.map((s) => [s.name, s.count]) }}
        >
          <BarList items={d.top_sources} />
        </ChartCard>
        <ChartCard
          title="Categories"
          description="AI-assigned topic, last 7 days"
          table={{ columns: ['Category', 'Articles'], rows: d.categories.map((s) => [categoryLabel(s.name), s.count]) }}
        >
          <BarList items={d.categories.slice(0, 6)} format={categoryLabel} />
        </ChartCard>
        <ChartCard
          title="Sentiment"
          description="AI-estimated tone, last 7 days"
          table={{ columns: ['Tone', 'Articles'], rows: d.sentiment.map((s) => [s.name, s.count]) }}
        >
          <SentimentBar counts={sentiment} label="Sentiment of articles in the last 7 days" />
          <SentimentLegend />
          <dl className="mt-4 grid grid-cols-3 gap-2 text-center">
            {(['positive', 'neutral', 'negative'] as const).map((t) => (
              <div key={t} className="rounded-md bg-muted/60 p-2">
                <dt className="text-xs text-muted-foreground capitalize">{t}</dt>
                <dd className="text-lg font-semibold tabular-nums">{formatNumber(sentiment[t] ?? 0)}</dd>
              </div>
            ))}
          </dl>
        </ChartCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <section className="lg:col-span-2" aria-labelledby="recent-heading">
          <div className="mb-3 flex items-center justify-between">
            <h2 id="recent-heading" className="text-lg font-semibold">
              Latest articles
            </h2>
            <Link to="/news" className="text-sm font-medium text-primary hover:underline">
              View all news
            </Link>
          </div>
          <div className="space-y-3">
            {d.recent_articles.map((a) => (
              <ArticleCard key={a.id} article={a} />
            ))}
          </div>
        </section>
        <Card className="h-fit">
          <CardHeader>
            <CardTitle className="text-base">Latest automation run</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            {d.latest_run ? (
              <>
                <div className="flex items-center justify-between">
                  <span className="capitalize">{d.latest_run.job_type}</span>
                  <RunStatusBadge status={d.latest_run.status} />
                </div>
                <dl className="grid grid-cols-2 gap-2">
                  <Stat label="Started" value={formatRelative(d.latest_run.started_at)} />
                  <Stat label="New articles" value={formatNumber(d.latest_run.articles_inserted)} />
                  <Stat label="Duplicates skipped" value={formatNumber(d.latest_run.duplicates_skipped)} />
                  <Stat label="AI analyses" value={formatNumber(d.latest_run.analyses_completed)} />
                </dl>
                <Link to={`/logs/${d.latest_run.id}`} className="inline-block font-medium text-primary hover:underline">
                  Run details
                </Link>
              </>
            ) : (
              <p className="text-muted-foreground">No runs recorded yet.</p>
            )}
            <p className="flex items-center gap-1 text-xs text-muted-foreground">
              <Tags className="size-3" aria-hidden="true" /> {d.monitored_keywords} keywords monitored
            </p>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium tabular-nums">{value}</dd>
    </div>
  )
}

export function Trend({ pct }: { pct: number | null }) {
  if (pct === null) return <Badge variant="outline">new</Badge>
  if (pct === 0) return <span className="text-xs text-muted-foreground">0%</span>
  const up = pct > 0
  const Icon = up ? TrendingUp : TrendingDown
  return (
    <span className={`inline-flex items-center gap-0.5 text-xs font-medium ${up ? 'text-positive-ink' : 'text-negative-ink'}`}>
      <Icon className="size-3" aria-hidden="true" />
      {up ? '+' : ''}
      {Math.round(pct)}%<span className="sr-only">{up ? ' increase' : ' decrease'}</span>
    </span>
  )
}
