import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowDown, ArrowLeft, ArrowUp, ArrowUpDown, CircleAlert, CircleCheck } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router'
import { createColumnHelper, rowSortingFeature, tableFeatures, useTable, type SortingState } from '@tanstack/react-table'

import { ChartCard, StackedRunsChart } from '@/components/charts'
import { StatusBadge } from '@/components/badges'
import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { Pagination } from '@/components/pagination'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api, type RunSortKey } from '@/lib/api'
import { formatDateTime, formatDuration, formatTime, formatNumber, formatRelative } from '@/lib/format'
import { t } from '@/lib/i18n'
import type { Run, RunDetail } from '@/lib/types'

/** Kept as a named export for other pages; the vocabulary lives in StatusBadge. */
export const RunStatusBadge = StatusBadge

export const JOB_LABEL: Record<string, string> = {
  pipeline: 'Collect + analyse',
  collect: 'Collect',
  process: 'Analyse backlog',
  report: 'Daily report',
  stories: 'Story grouping',
}
const AI_MODE: Record<string, string> = { llm: 'Full AI analysis', 'embeddings-only': 'Topics only, no AI summaries', 'no-llm': 'No AI summaries', 'not-run': 'Not run', skipped: 'Skipped' }
const TRIGGER_LABEL: Record<string, string> = { schedule: 'Scheduled', manual: 'Manual', local: 'Local', admin: 'Admin' }

export function LogsPage() {
  const { id } = useParams()
  return id ? <RunPage id={Number(id)} /> : <RunList />
}

const SORT_KEYS: RunSortKey[] = [
  'started_at',
  'status',
  'duration_ms',
  'articles_inserted',
  'duplicates_skipped',
  'analyses_completed',
  'error_count',
]

const features = tableFeatures({ rowSortingFeature })
const col = createColumnHelper<typeof features, Run>()

const num = (v: number) => <div className="text-right tabular-nums">{formatNumber(v)}</div>

const columns = col.columns([
  col.display({
    id: 'run',
    header: () => t('Run'),
    enableSorting: false,
    cell: ({ row: { original: r } }) => (
      <div className="min-w-40">
        <Link to={`/logs/${r.id}`} className="font-medium hover:text-primary hover:underline">
          #{r.id} {t(JOB_LABEL[r.job_type] ?? r.job_type)}
        </Link>
        <div className="text-xs text-muted-foreground">{t(TRIGGER_LABEL[r.trigger] ?? r.trigger)}</div>
      </div>
    ),
  }),
  col.accessor('status', { header: () => t('Status'), cell: ({ row }) => <RunStatusBadge status={row.original.status} /> }),
  col.accessor('started_at', {
    header: () => t('Started'),
    cell: ({ row: { original: r } }) => (
      <time dateTime={r.started_at} title={formatDateTime(r.started_at)} className="whitespace-nowrap">
        {formatRelative(r.started_at)}
      </time>
    ),
  }),
  col.accessor('duration_ms', {
    header: () => t('Duration'),
    meta: { numeric: true },
    cell: ({ row }) => <div className="text-right tabular-nums">{formatDuration(row.original.duration_ms)}</div>,
  }),
  col.accessor('articles_inserted', { header: () => t('New'), meta: { numeric: true }, cell: ({ row }) => num(row.original.articles_inserted) }),
  col.accessor('duplicates_skipped', {
    header: () => t('Duplicates'),
    meta: { numeric: true },
    cell: ({ row }) => num(row.original.duplicates_skipped),
  }),
  col.accessor('analyses_completed', {
    header: () => t('AI done'),
    meta: { numeric: true },
    cell: ({ row: { original: r } }) => (
      <div className="text-right tabular-nums">
        {formatNumber(r.analyses_completed)}
        {r.analyses_failed > 0 && <span className="text-destructive"> {t('/ {n} failed', { n: r.analyses_failed })}</span>}
      </div>
    ),
  }),
  col.accessor('error_count', {
    header: () => t('Errors'),
    meta: { numeric: true },
    cell: ({ row: { original: r } }) => (
      <div className={`text-right tabular-nums ${r.error_count ? 'font-medium text-destructive' : ''}`}>{formatNumber(r.error_count)}</div>
    ),
  }),
])

/** Collection runs among the 25 most recent jobs, oldest first, as a stacked bar chart. */
function RunActivity() {
  const query = useQuery({
    queryKey: ['runs', 'activity'],
    queryFn: ({ signal }) => api.runs(1, undefined, signal),
    refetchInterval: 60_000,
  })
  if (query.isError) return null
  const runs = (query.data?.items ?? []).filter((r) => r.job_type === 'pipeline' || r.job_type === 'collect').reverse()
  if (query.isSuccess && runs.length === 0) return null
  const data = runs.map((r) => ({
    label: formatTime(r.started_at),
    detail: `#${r.id}, ${formatDateTime(r.started_at)}`,
    inserted: r.articles_inserted,
    duplicates: r.duplicates_skipped,
  }))
  return (
    <div className="mb-6">
      <ChartCard
        title={t('New articles per run')}
        description={query.isSuccess ? t('Last {n} collection runs', { n: runs.length }) : undefined}
        table={{
          columns: [t('Run'), t('New'), t('Duplicates')],
          rows: runs.map((r) => [`#${r.id} ${formatDateTime(r.started_at)}`, r.articles_inserted, r.duplicates_skipped]),
        }}
      >
        {query.isPending ? <LoadingBlock label={t('runs')} rows={1} /> : <StackedRunsChart data={data} />}
      </ChartCard>
    </div>
  )
}

function RunList() {
  const [params, setParams] = useSearchParams()
  const page = Math.max(1, Number(params.get('page')) || 1)
  const job = params.get('job') ?? ''
  const sortParam = params.get('sort') as RunSortKey | null
  const sort: RunSortKey = sortParam && SORT_KEYS.includes(sortParam) ? sortParam : 'started_at'
  const order: 'asc' | 'desc' = params.get('order') === 'asc' ? 'asc' : 'desc'
  const query = useQuery({
    queryKey: ['runs', page, job, sort, order],
    queryFn: ({ signal }) => api.runs(page, job || undefined, signal, sort, order),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  })

  const update = (changes: Record<string, string>) => {
    const next = new URLSearchParams(params)
    Object.entries(changes).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)))
    if (!('page' in changes)) next.delete('page')
    setParams(next, { replace: true })
  }

  return (
    <>
      <PageHeader
        title={t('Automation Logs')}
        description={t(
          'When news was last collected and analysed, how many new articles each update found, and any problems.',
        )}
        actions={
          <FilterSelect
            id="job"
            label={t('Update type')}
            value={job}
            onChange={(v) => update({ job: v })}
            options={Object.entries(JOB_LABEL).map(([value, label]) => ({ value, label: t(label) }))}
          />
        }
      />
      <RunActivity />
      <QueryState
        query={query}
        label={t('runs')}
        loading={<LoadingBlock label={t('runs')} rows={6} />}
        isEmpty={(d) => d.items.length === 0}
        empty={<EmptyBlock title={t('No runs recorded')}>{job ? t('No updates of this type yet.') : t('No updates have run yet.')}</EmptyBlock>}
      >
        {(d) => (
          <RunsTable
            runs={d.items}
            sort={sort}
            order={order}
            busy={query.isFetching}
            onSort={(key, dir) => update({ sort: key === 'started_at' && dir === 'desc' ? '' : key, order: dir === 'desc' ? '' : dir })}
          />
        )}
      </QueryState>
      {query.data && (
        <Pagination
          page={query.data.page}
          pages={query.data.pages}
          total={query.data.total}
          countLabel={(n) => t('{n} runs', { n })}
          onPage={(p) => update({ page: String(p) })}
        />
      )}
    </>
  )
}

/** shadcn data table (TanStack Table v9) with sorting done by the API across all runs. */
function RunsTable({
  runs,
  sort,
  order,
  busy,
  onSort,
}: {
  runs: Run[]
  sort: RunSortKey
  order: 'asc' | 'desc'
  busy: boolean
  onSort: (key: RunSortKey, order: 'asc' | 'desc') => void
}) {
  const sorting: SortingState = [{ id: sort, desc: order === 'desc' }]
  const table = useTable({
    features,
    data: runs,
    columns,
    manualSorting: true,
    enableSortingRemoval: false,
    state: { sorting },
    onSortingChange: (updater) => {
      const next = typeof updater === 'function' ? updater(sorting) : updater
      const first = next[0]
      if (first) onSort(first.id as RunSortKey, first.desc ? 'desc' : 'asc')
    },
  })

  return (
    <div className="overflow-hidden rounded-xl border bg-card shadow-[0_1px_2px_rgb(16_24_40/0.04)]" aria-busy={busy}>
      <Table>
        <TableHeader>
          {table.getHeaderGroups().map((group) => (
            <TableRow key={group.id}>
              {group.headers.map((header) => {
                const sorted = header.column.getIsSorted()
                const numeric = (header.column.columnDef.meta as { numeric?: boolean } | undefined)?.numeric
                const Icon = sorted === 'asc' ? ArrowUp : sorted === 'desc' ? ArrowDown : ArrowUpDown
                return (
                  <TableHead
                    key={header.id}
                    scope="col"
                    aria-sort={sorted === 'asc' ? 'ascending' : sorted === 'desc' ? 'descending' : undefined}
                    className={numeric ? 'text-right' : undefined}
                  >
                    {header.column.getCanSort() ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        className={`-mx-2 h-8 gap-1 px-2 font-medium ${numeric ? 'ml-auto flex' : ''} ${sorted ? 'text-foreground' : 'text-text-secondary'}`}
                        onClick={() => header.column.toggleSorting(sorted === 'desc' ? false : true)}
                      >
                        <table.FlexRender header={header} />
                        <Icon className="size-3.5" aria-hidden="true" />
                      </Button>
                    ) : (
                      <table.FlexRender header={header} />
                    )}
                  </TableHead>
                )
              })}
            </TableRow>
          ))}
        </TableHeader>
        <TableBody>
          {table.getRowModel().rows.map((row) => (
            <TableRow key={row.id}>
              {row.getAllCells().map((cell) => (
                <TableCell key={cell.id}>
                  <table.FlexRender cell={cell} />
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function RunPage({ id }: { id: number }) {
  const query = useQuery({
    queryKey: ['run', id],
    queryFn: ({ signal }) => api.run(id, signal),
    enabled: Number.isInteger(id) && id > 0,
  })
  return (
    <>
      <Link to="/logs" className="mb-4 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" /> {t('All runs')}
      </Link>
      <QueryState query={query} label={t('run')} loading={<LoadingBlock label={t('run')} />}>
        {(r) => <RunDetailView r={r} />}
      </QueryState>
    </>
  )
}

type SourceDetail = { status?: string; discovered?: number; inserted?: number; duplicates?: number; errors?: number }

function RunDetailView({ r }: { r: RunDetail }) {
  const sources = useQuery({ queryKey: ['sources'], queryFn: ({ signal }) => api.sources(signal) })
  const sourceName = (slug: string) => sources.data?.find((s) => s.slug === slug)?.name ?? slug
  const sourceRows = Object.entries(r.details).filter(
    (e): e is [string, SourceDetail] => typeof e[1] === 'object' && e[1] !== null && 'discovered' in (e[1] as object),
  )
  return (
    <div className="space-y-6">
      <PageHeader title={t('Run #{id}: {job}', { id: r.id, job: t(JOB_LABEL[r.job_type] ?? r.job_type) })} actions={<RunStatusBadge status={r.status} />} />
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ['Started', formatDateTime(r.started_at)],
          ['Duration', formatDuration(r.duration_ms)],
          ['Trigger', t(TRIGGER_LABEL[r.trigger] ?? r.trigger)],
          ['AI mode', r.ai_status ? t(AI_MODE[r.ai_status] ?? r.ai_status) : '—'],
          ['Discovered', formatNumber(r.articles_discovered)],
          ['New articles', formatNumber(r.articles_inserted)],
          ['Duplicates skipped', formatNumber(r.duplicates_skipped)],
          ['AI analyses', t('{done} done, {failed} failed', { done: formatNumber(r.analyses_completed), failed: formatNumber(r.analyses_failed) })],
        ].map(([label, value]) => (
          <div key={label} className="rounded-lg border bg-card p-3">
            <dt className="text-xs text-muted-foreground">{t(label)}</dt>
            <dd className="mt-0.5 font-medium">{value}</dd>
          </div>
        ))}
      </dl>
      {r.message && <p className="rounded-md border bg-card p-3 text-sm">{r.message}</p>}
      <StoryStats details={r.details} />
      {sourceRows.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-subsection">{t('Per source')}</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">{t('Source')}</TableHead>
                  <TableHead scope="col">{t('Status')}</TableHead>
                  <TableHead scope="col" className="text-right">{t('Discovered')}</TableHead>
                  <TableHead scope="col" className="text-right">{t('New')}</TableHead>
                  <TableHead scope="col" className="text-right">{t('Duplicates')}</TableHead>
                  <TableHead scope="col" className="text-right">{t('Errors')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sourceRows.map(([slug, d]) => (
                  <TableRow key={slug}>
                    <TableCell className="font-medium">{sourceName(slug)}</TableCell>
                    <TableCell>
                      <RunStatusBadge status={d.status === 'ok' ? 'success' : (d.status ?? 'skipped')} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{d.discovered ?? 0}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.inserted ?? 0}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.duplicates ?? 0}</TableCell>
                    <TableCell className="text-right tabular-nums">{d.errors ?? 0}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
      {r.errors.length === 0 ? (
        <p className="flex items-center gap-2 text-sm text-text-secondary">
          <CircleCheck className="size-4 text-success" aria-hidden="true" /> {t('No errors in this run.')}
        </p>
      ) : (
        <Card className="border-destructive/30">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-subsection">
              <CircleAlert className="size-4 text-destructive" aria-hidden="true" />
              {t('Errors ({n})', { n: r.errors.length })}
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="divide-y">
              {r.errors.map((e, i) => (
                <li key={i} className="py-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">{t(e.stage)}</Badge>
                    {e.source_slug && <Badge variant="secondary">{sourceName(e.source_slug)}</Badge>}
                    <span className="font-mono text-xs text-text-secondary">{e.error_type}</span>
                  </div>
                  <p className="mt-1 [overflow-wrap:anywhere]">{e.message}</p>
                  {e.url && (
                    <a href={e.url} target="_blank" rel="noopener noreferrer" className="text-xs text-link hover:underline [overflow-wrap:anywhere]">
                      {e.url}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

type StoryDetails = { clustered?: number; new_stories?: number; joined?: number; deferred?: number }
type StoryAnalysisDetails = { completed?: number; failed?: number; unchanged?: number }

/** Story grouping (rule-based) and story analysis (AI) counts, when the run did them. */
function StoryStats({ details }: { details: Record<string, unknown> }) {
  const s = details.stories as StoryDetails | undefined
  const a = details.story_analysis as StoryAnalysisDetails | undefined
  if (!s && !a) return null
  const items: [string, string][] = []
  if (s) {
    items.push(['Articles grouped', formatNumber(s.clustered ?? 0)])
    items.push(['Joined a story', formatNumber(s.joined ?? 0)])
    items.push(['New stories', formatNumber(s.new_stories ?? 0)])
    if (s.deferred) items.push(['Waiting for more history', formatNumber(s.deferred)])
  }
  if (a) items.push(['Story analyses', t('{done} done, {failed} failed', { done: formatNumber(a.completed ?? 0), failed: formatNumber(a.failed ?? 0) })])
  return (
    <section aria-labelledby="story-stats-heading">
      <h2 id="story-stats-heading" className="mb-2 text-subsection">{t('Story Intelligence')}</h2>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {items.map(([label, value]) => (
          <div key={label} className="rounded-lg border bg-card p-3">
            <dt className="text-xs text-muted-foreground">{t(label)}</dt>
            <dd className="mt-0.5 font-medium tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
