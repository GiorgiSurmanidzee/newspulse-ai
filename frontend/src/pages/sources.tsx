import { useQuery } from '@tanstack/react-query'
import { CheckCircle2, ChevronDown, CircleDashed, CircleSlash, ExternalLink, TriangleAlert, XCircle } from 'lucide-react'

import { ChartCard, HBarChart } from '@/components/charts'
import { PageHeader } from '@/components/layout'
import { LoadingBlock, QueryState } from '@/components/query-state'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '@/lib/api'
import { formatNumber, formatRelative, languageLabel } from '@/lib/format'
import { t, tData } from '@/lib/i18n'
import type { Source, SourceStatus } from '@/lib/types'

const STATUS: Record<SourceStatus, { label: string; icon: typeof CheckCircle2; cls: string }> = {
  operational: { label: 'Operational', icon: CheckCircle2, cls: 'text-success-ink border-success/30 bg-success/10' },
  degraded: { label: 'Degraded', icon: TriangleAlert, cls: 'text-warning-ink border-amber-300 bg-amber-50' },
  failing: { label: 'Failing', icon: XCircle, cls: 'text-destructive border-destructive/30 bg-destructive/10' },
  disabled: { label: 'Disabled', icon: CircleSlash, cls: 'text-muted-foreground' },
  pending: { label: 'Not run yet', icon: CircleDashed, cls: 'text-muted-foreground' },
}

const METHOD_LABEL: Record<string, string> = { rss: 'RSS feed', html: 'Public listing page', sitemap: 'News sitemap' }

export function SourcesPage() {
  const query = useQuery({ queryKey: ['sources'], queryFn: ({ signal }) => api.sources(signal) })
  return (
    <>
      <PageHeader
        title={t('Sources')}
        description={t(
          'Public Georgian news sources we monitor. Each was checked for robots.txt and its terms of use; we fetch politely (identified bot, at most one request per second per site) and store only headlines, links, dates and our own summaries.',
        )}
      />
      <QueryState query={query} label={t('sources')} loading={<LoadingBlock label={t('sources')} />} isEmpty={(d) => d.length === 0}>
        {(list) => {
          const weekly = [...list].sort((a, b) => b.articles_last_7d - a.articles_last_7d)
          return (
            <div className="space-y-6">
              <ChartCard
                title={t('Articles in the last 7 days')}
                description={t('Headlines collected per source')}
                table={{
                  columns: [t('Source'), t('Last 7 days'), t('All time')],
                  rows: weekly.map((s) => [s.name, s.articles_last_7d, s.article_count]),
                }}
              >
                <HBarChart name={t('Articles')} items={weekly.map((s) => ({ name: s.name, count: s.articles_last_7d }))} />
              </ChartCard>
              <div className="grid gap-4 md:grid-cols-2">
                {list.map((s) => (
                  <SourceCard key={s.slug} s={s} />
                ))}
              </div>
            </div>
          )
        }}
      </QueryState>
    </>
  )
}

function SourceCard({ s }: { s: Source }) {
  const st = STATUS[s.status]
  return (
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-3">
        <div className="min-w-0">
          <CardTitle className="text-base">{s.name}</CardTitle>
          <CardDescription>
            <a href={s.homepage_url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 hover:underline">
              {new URL(s.homepage_url).host}
              <ExternalLink className="size-3" aria-hidden="true" />
              <span className="sr-only">{t('(opens in a new tab)')}</span>
            </a>
          </CardDescription>
        </div>
        <Badge variant="outline" className={`gap-1 ${st.cls}`}>
          <st.icon aria-hidden="true" /> {t(st.label)}
        </Badge>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label={t('Articles')} value={formatNumber(s.article_count)} />
          <Stat label={t('Last 7 days')} value={formatNumber(s.articles_last_7d)} />
          <Stat label={t('Latest article')} value={s.last_article_at ? formatRelative(s.last_article_at) : '—'} />
          <Stat label={t('Last checked')} value={s.last_collected_at ? formatRelative(s.last_collected_at) : '—'} />
        </dl>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="secondary">{t(METHOD_LABEL[s.method] ?? s.method)}</Badge>
          <Badge variant="secondary">{languageLabel(s.language)}</Badge>
          <Badge variant="outline">{s.display_excerpt ? t('Excerpts shown (terms permit)') : t('Headline + link only')}</Badge>
        </div>
        {s.terms_note && (
          <details className="group rounded-lg border bg-muted/30">
            <summary className="flex list-none items-center justify-between gap-2 px-3 py-2 text-xs font-medium [&::-webkit-details-marker]:hidden">
              {t('Terms review')}
              <ChevronDown className="size-4 text-muted-foreground transition-transform group-open:rotate-180" aria-hidden="true" />
            </summary>
            <p className="border-t px-3 py-2.5 text-xs leading-relaxed text-foreground/80">
              {tData(s.terms_note)}
              {s.terms_url && (
                <>
                  {' '}
                  <a href={s.terms_url} target="_blank" rel="noopener noreferrer" className="text-primary underline underline-offset-2">
                    {t('Read terms')}
                    <span className="sr-only">
                      {' '}
                      {s.name} {t('(opens in a new tab)')}
                    </span>
                  </a>
                </>
              )}
            </p>
          </details>
        )}
      </CardContent>
    </Card>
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
