import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ArrowLeft, CheckCircle2, CircleDashed, Loader2, MinusCircle, TriangleAlert, XCircle } from 'lucide-react'
import { Link, useParams, useSearchParams } from 'react-router'

import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { Pagination } from '@/components/pagination'
import { EmptyBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { api } from '@/lib/api'
import { formatDateTime, formatDuration, formatNumber, formatRelative } from '@/lib/format'
import type { Run, RunDetail } from '@/lib/types'

const RUN_STATUS = {
  running: { label: 'Running', icon: Loader2, cls: 'text-primary border-primary/30 bg-accent' },
  success: { label: 'Success', icon: CheckCircle2, cls: 'text-success-ink border-success/30 bg-success/10' },
  partial: { label: 'Partial', icon: TriangleAlert, cls: 'text-warning-ink border-amber-300 bg-amber-50' },
  failed: { label: 'Failed', icon: XCircle, cls: 'text-destructive border-destructive/30 bg-destructive/10' },
  skipped: { label: 'Skipped', icon: MinusCircle, cls: 'text-muted-foreground' },
} as const

export function RunStatusBadge({ status }: { status: string }) {
  const s = RUN_STATUS[status as keyof typeof RUN_STATUS] ?? { label: status, icon: CircleDashed, cls: '' }
  return (
    <Badge variant="outline" className={`gap-1 ${s.cls}`}>
      <s.icon aria-hidden="true" /> {s.label}
    </Badge>
  )
}

const JOB_LABEL: Record<string, string> = {
  pipeline: 'Collect + analyse',
  collect: 'Collect',
  process: 'Analyse backlog',
  report: 'Daily report',
}
const TRIGGER_LABEL: Record<string, string> = { schedule: 'Scheduled', manual: 'Manual', local: 'Local', admin: 'Admin' }

export function LogsPage() {
  const { id } = useParams()
  return id ? <RunPage id={Number(id)} /> : <RunList />
}

function RunList() {
  const [params, setParams] = useSearchParams()
  const page = Math.max(1, Number(params.get('page')) || 1)
  const job = params.get('job') ?? ''
  const query = useQuery({
    queryKey: ['runs', page, job],
    queryFn: ({ signal }) => api.runs(page, job || undefined, signal),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  })
  return (
    <>
      <PageHeader
        title="Automation Logs"
        description="Every scheduled job run: collection and AI analysis every two hours, and the daily report. Jobs run on GitHub Actions; this page reads their records from the database."
        actions={
          <FilterSelect
            id="job"
            label="Job type"
            value={job}
            onChange={(v) => setParams(v ? { job: v } : {}, { replace: true })}
            options={Object.entries(JOB_LABEL).map(([value, label]) => ({ value, label }))}
          />
        }
      />
      <QueryState
        query={query}
        label="runs"
        loading={<LoadingBlock label="runs" rows={6} />}
        isEmpty={(d) => d.items.length === 0}
        empty={<EmptyBlock title="No runs recorded">{job ? 'No runs of this job type yet.' : 'The first scheduled job has not run yet.'}</EmptyBlock>}
      >
        {(d) => (
          <Card>
            <CardContent className="overflow-x-auto pt-2">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead scope="col">Run</TableHead>
                    <TableHead scope="col">Status</TableHead>
                    <TableHead scope="col">Started</TableHead>
                    <TableHead scope="col" className="text-right">
                      Duration
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      New
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      Duplicates
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      AI done
                    </TableHead>
                    <TableHead scope="col" className="text-right">
                      Errors
                    </TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.items.map((r) => (
                    <RunRow key={r.id} r={r} />
                  ))}
                </TableBody>
              </Table>
            </CardContent>
          </Card>
        )}
      </QueryState>
      {query.data && (
        <Pagination
          page={query.data.page}
          pages={query.data.pages}
          total={query.data.total}
          noun="runs"
          onPage={(p) => setParams({ ...(job ? { job } : {}), page: String(p) })}
        />
      )}
    </>
  )
}

function RunRow({ r }: { r: Run }) {
  return (
    <TableRow>
      <TableCell>
        <Link to={`/logs/${r.id}`} className="font-medium hover:text-primary hover:underline">
          #{r.id} {JOB_LABEL[r.job_type] ?? r.job_type}
        </Link>
        <div className="text-xs text-muted-foreground">{TRIGGER_LABEL[r.trigger] ?? r.trigger}</div>
      </TableCell>
      <TableCell>
        <RunStatusBadge status={r.status} />
      </TableCell>
      <TableCell className="whitespace-nowrap">
        <time dateTime={r.started_at} title={formatDateTime(r.started_at)}>
          {formatRelative(r.started_at)}
        </time>
      </TableCell>
      <TableCell className="text-right tabular-nums">{formatDuration(r.duration_ms)}</TableCell>
      <TableCell className="text-right tabular-nums">{formatNumber(r.articles_inserted)}</TableCell>
      <TableCell className="text-right tabular-nums">{formatNumber(r.duplicates_skipped)}</TableCell>
      <TableCell className="text-right tabular-nums">
        {formatNumber(r.analyses_completed)}
        {r.analyses_failed > 0 && <span className="text-destructive"> / {r.analyses_failed} failed</span>}
      </TableCell>
      <TableCell className={`text-right tabular-nums ${r.error_count ? 'font-medium text-destructive' : ''}`}>{formatNumber(r.error_count)}</TableCell>
    </TableRow>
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
        <ArrowLeft className="size-4" aria-hidden="true" /> All runs
      </Link>
      <QueryState query={query} label="run" loading={<LoadingBlock label="run" />}>
        {(r) => <RunDetailView r={r} />}
      </QueryState>
    </>
  )
}

type SourceDetail = { status?: string; discovered?: number; inserted?: number; duplicates?: number; errors?: number }

function RunDetailView({ r }: { r: RunDetail }) {
  const sourceRows = Object.entries(r.details).filter(
    (e): e is [string, SourceDetail] => typeof e[1] === 'object' && e[1] !== null && 'discovered' in (e[1] as object),
  )
  return (
    <div className="space-y-6">
      <PageHeader title={`Run #${r.id} · ${JOB_LABEL[r.job_type] ?? r.job_type}`} actions={<RunStatusBadge status={r.status} />} />
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ['Started', formatDateTime(r.started_at)],
          ['Duration', formatDuration(r.duration_ms)],
          ['Trigger', TRIGGER_LABEL[r.trigger] ?? r.trigger],
          ['AI mode', r.ai_status ?? '—'],
          ['Discovered', formatNumber(r.articles_discovered)],
          ['New articles', formatNumber(r.articles_inserted)],
          ['Duplicates skipped', formatNumber(r.duplicates_skipped)],
          ['AI analyses', `${formatNumber(r.analyses_completed)} done, ${formatNumber(r.analyses_failed)} failed`],
        ].map(([label, value]) => (
          <div key={label} className="rounded-lg border bg-card p-3">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className="mt-0.5 font-medium">{value}</dd>
          </div>
        ))}
      </dl>
      {r.message && <p className="rounded-md border bg-card p-3 text-sm">{r.message}</p>}
      {sourceRows.length > 0 && (
        <Card>
          <CardHeader>
            <CardTitle className="text-base">Per source</CardTitle>
          </CardHeader>
          <CardContent className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead scope="col">Source</TableHead>
                  <TableHead scope="col">Status</TableHead>
                  <TableHead scope="col" className="text-right">
                    Discovered
                  </TableHead>
                  <TableHead scope="col" className="text-right">
                    New
                  </TableHead>
                  <TableHead scope="col" className="text-right">
                    Duplicates
                  </TableHead>
                  <TableHead scope="col" className="text-right">
                    Errors
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sourceRows.map(([slug, d]) => (
                  <TableRow key={slug}>
                    <TableCell className="font-medium">{slug}</TableCell>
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
      <Card>
        <CardHeader>
          <CardTitle className="text-base">Errors ({r.errors.length})</CardTitle>
        </CardHeader>
        <CardContent>
          {r.errors.length ? (
            <ul className="divide-y">
              {r.errors.map((e, i) => (
                <li key={i} className="py-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="outline">{e.stage}</Badge>
                    {e.source_slug && <Badge variant="secondary">{e.source_slug}</Badge>}
                    <span className="font-mono text-xs">{e.error_type}</span>
                  </div>
                  <p className="mt-1 [overflow-wrap:anywhere]">{e.message}</p>
                  {e.url && (
                    <a href={e.url} target="_blank" rel="noopener noreferrer" className="text-xs text-primary hover:underline [overflow-wrap:anywhere]">
                      {e.url}
                    </a>
                  )}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No errors in this run.</p>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
