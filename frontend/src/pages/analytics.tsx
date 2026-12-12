import { useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { useSearchParams } from 'react-router'

import { BarList, ChartCard, colorMap, MultiLineChart, SentimentBar, SentimentLegend, VolumeChart } from '@/components/charts'
import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { api } from '@/lib/api'
import { categoryLabel, formatDay, formatNumber, languageLabel } from '@/lib/format'
import type { Analytics, SeriesPoint } from '@/lib/types'

const DAY_OPTIONS = [
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
]

export function AnalyticsPage() {
  const [params, setParams] = useSearchParams()
  const days = Number(params.get('days')) || 30
  const query = useQuery({ queryKey: ['analytics', days], queryFn: ({ signal }) => api.analytics(days, signal) })
  return (
    <>
      <PageHeader
        title="Analytics"
        description="Publication volume, sources, topics and tone. Counts are computed directly from the database; categories, sentiment and AI keywords come from the AI analysis."
        actions={
          <FilterSelect
            id="a-days"
            label="Period"
            value={String(days)}
            allLabel={null}
            onChange={(v) => setParams({ days: v }, { replace: true })}
            options={DAY_OPTIONS}
          />
        }
      />
      <QueryState
        query={query}
        label="analytics"
        loading={<LoadingBlock label="analytics" rows={4} />}
        isEmpty={(d) => d.total_articles === 0}
        empty={<EmptyBlock title="No articles in this period">Choose a longer period.</EmptyBlock>}
      >
        {(d) => <AnalyticsView d={d} />}
      </QueryState>
    </>
  )
}

/** Keys of a series, ordered by total, capped; the rest are dropped (no 9th generated hue). */
function topKeys(points: SeriesPoint[], max = 6): string[] {
  const totals = new Map<string, number>()
  points.forEach((p) => Object.entries(p.values).forEach(([k, v]) => totals.set(k, (totals.get(k) ?? 0) + v)))
  return [...totals.entries()].sort((a, b) => b[1] - a[1]).slice(0, max).map(([k]) => k)
}

function seriesTable(points: SeriesPoint[], keys: string[]) {
  return { columns: ['Day', ...keys], rows: points.map((p) => [formatDay(p.day), ...keys.map((k) => p.values[k] ?? 0)]) }
}

function AnalyticsView({ d }: { d: Analytics }) {
  const sourceKeys = useMemo(() => topKeys(d.volume_by_source, 8), [d.volume_by_source])
  // Colour follows the source everywhere: keyed on the full source list, not on who published this period.
  const allSources = useQuery({ queryKey: ['sources'], queryFn: ({ signal }) => api.sources(signal) })
  const sourceColors = useMemo(
    () => colorMap((allSources.data ?? []).map((s) => s.name).concat(d.sources.map((s) => s.name)).filter((v, i, a) => a.indexOf(v) === i)),
    [allSources.data, d.sources],
  )
  const kwKeys = useMemo(() => topKeys(d.keyword_trends, 5), [d.keyword_trends])
  const kwColors = useMemo(() => colorMap(kwKeys), [kwKeys])
  const analysed = d.processing.find((p) => p.name === 'completed')?.count ?? 0

  return (
    <div className="space-y-6">
      <p className="text-sm text-muted-foreground">
        {formatNumber(d.total_articles)} articles in the last {d.days} days · {formatNumber(analysed)} analysed by AI
      </p>
      <ChartCard
        title="Publication volume"
        description="Articles per day across all sources"
        table={{ columns: ['Day', 'Articles'], rows: d.volume.map((v) => [formatDay(v.day), v.count]) }}
      >
        <VolumeChart data={d.volume} height={240} />
      </ChartCard>

      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard title="Volume by source" description="Articles per day" table={seriesTable(d.volume_by_source, sourceKeys)}>
          <MultiLineChart data={d.volume_by_source} keys={sourceKeys} colors={sourceColors} />
        </ChartCard>
        <ChartCard
          title="Keyword trends"
          description="Daily mentions of the most-mentioned monitored keywords (rule-based matching)"
          table={seriesTable(d.keyword_trends, kwKeys)}
        >
          {kwKeys.length ? (
            <MultiLineChart data={d.keyword_trends} keys={kwKeys} colors={kwColors} />
          ) : (
            <p className="py-10 text-center text-sm text-muted-foreground">No keyword mentions in this period.</p>
          )}
        </ChartCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <ChartCard title="Sources" table={{ columns: ['Source', 'Articles'], rows: d.sources.map((s) => [s.name, s.count]) }}>
          <BarList items={d.sources} />
        </ChartCard>
        <ChartCard title="Categories" description="AI-assigned" table={{ columns: ['Category', 'Articles'], rows: d.categories.map((s) => [categoryLabel(s.name), s.count]) }}>
          <BarList items={d.categories} format={categoryLabel} />
        </ChartCard>
        <ChartCard title="Languages" description="Detected from the script" table={{ columns: ['Language', 'Articles'], rows: d.languages.map((s) => [languageLabel(s.name), s.count]) }}>
          <BarList items={d.languages} format={languageLabel} />
        </ChartCard>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <ChartCard
          title="Sentiment by category"
          description="AI-estimated tone of the reported events"
          table={{
            columns: ['Category', 'Positive', 'Neutral', 'Negative'],
            rows: d.sentiment_by_category.map((r) => [categoryLabel(r.category), r.positive, r.neutral, r.negative]),
          }}
        >
          {d.sentiment_by_category.length ? (
            <>
              <ul className="space-y-3">
                {d.sentiment_by_category.map((r) => (
                  <li key={r.category} className="grid grid-cols-[7rem_minmax(0,1fr)_2.5rem] items-center gap-3 text-sm">
                    <span className="truncate">{categoryLabel(r.category)}</span>
                    <SentimentBar counts={{ positive: r.positive, neutral: r.neutral, negative: r.negative }} label={categoryLabel(r.category)} />
                    <span className="text-right tabular-nums text-muted-foreground">{r.positive + r.neutral + r.negative}</span>
                  </li>
                ))}
              </ul>
              <SentimentLegend />
            </>
          ) : (
            <p className="py-10 text-center text-sm text-muted-foreground">No sentiment data yet.</p>
          )}
        </ChartCard>
        <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-1 xl:grid-cols-2">
          <ChartCard title="Top monitored keywords" description="Rule-based mentions" table={{ columns: ['Keyword', 'Mentions'], rows: d.top_keywords.map((s) => [s.name, s.count]) }}>
            <BarList items={d.top_keywords.slice(0, 8)} />
          </ChartCard>
          <ChartCard title="Top AI keywords" description="Extracted by the LLM" table={{ columns: ['Keyword', 'Articles'], rows: d.top_ai_keywords.map((s) => [s.name, s.count]) }}>
            <BarList items={d.top_ai_keywords.slice(0, 8)} />
          </ChartCard>
        </div>
      </div>
    </div>
  )
}
