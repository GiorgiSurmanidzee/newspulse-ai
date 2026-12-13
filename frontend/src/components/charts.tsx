import { ChartLine, Table2 } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import { Area, AreaChart, Bar, BarChart, CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { ChartContainer, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { formatDay, formatNumber, sentimentLabel } from '@/lib/format'
import { t } from '@/lib/i18n'
import type { DailyCount, NameCount, SeriesPoint } from '@/lib/types'

/** Fixed categorical order (validated for colour-vision deficiency). Never cycled. */
export const SERIES_COLORS = [
  'var(--chart-1)',
  'var(--chart-2)',
  'var(--chart-3)',
  'var(--chart-4)',
  'var(--chart-5)',
  'var(--chart-6)',
  'var(--chart-7)',
  'var(--chart-8)',
]

/** Colour follows the entity: assign by a stable key list, not by current rank. */
export function colorMap(keys: string[]): Record<string, string> {
  return Object.fromEntries([...keys].sort().map((k, i) => [k, SERIES_COLORS[i] ?? 'var(--muted-foreground)']))
}


export function ChartCard({
  title,
  description,
  table,
  children,
  action,
}: {
  title: string
  description?: string
  table: { columns: string[]; rows: (string | number)[][] }
  children: ReactNode
  action?: ReactNode
}) {
  const [showTable, setShowTable] = useState(false)
  const id = useId()
  return (
    <Card className="min-w-0">
      <CardHeader className="flex flex-row items-start justify-between gap-2">
        <div className="min-w-0">
          <CardTitle className="text-base">{title}</CardTitle>
          {description && <CardDescription>{description}</CardDescription>}
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {action}
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                className="size-8 text-muted-foreground"
                aria-pressed={showTable}
                aria-controls={id}
                aria-label={t(showTable ? 'Show chart: {title}' : 'Show table: {title}', { title })}
                onClick={() => setShowTable((v) => !v)}
              >
                {showTable ? <ChartLine aria-hidden="true" /> : <Table2 aria-hidden="true" />}
              </Button>
            </TooltipTrigger>
            <TooltipContent>{showTable ? t('Chart') : t('Table')}</TooltipContent>
          </Tooltip>
        </div>
      </CardHeader>
      <CardContent id={id}>
        {showTable ? <DataTable caption={title} {...table} /> : children}
      </CardContent>
    </Card>
  )
}

function DataTable({ caption, columns, rows }: { caption: string; columns: string[]; rows: (string | number)[][] }) {
  return (
    <div className="max-h-72 overflow-auto">
      <table className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="sticky top-0 bg-card">
          <tr>
            {columns.map((c, i) => (
              <th key={c} scope="col" className={`py-1.5 font-medium text-muted-foreground ${i ? 'text-right' : 'text-left'}`}>
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t">
              {r.map((cell, j) => (
                <td key={j} className={`py-1.5 ${j ? 'text-right tabular-nums' : ''}`}>
                  {typeof cell === 'number' ? formatNumber(cell) : cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Recharts needs CSS-safe series keys; names such as "Interpressnews (English)" become s0, s1… */
function seriesConfig(keys: string[], colors: Record<string, string>, labelFor: (k: string) => string) {
  const config: ChartConfig = {}
  keys.forEach((k, i) => (config[`s${i}`] = { label: labelFor(k), color: colors[k] }))
  return config
}

const dayLabel = (_: unknown, payload: readonly { payload?: { day?: string } }[]) => {
  const day = payload?.[0]?.payload?.day
  return day ? formatDay(day) : ''
}

/** One series over time (magnitude): a single-hue area. */
export function VolumeChart({ data, name, height = 220 }: { data: DailyCount[]; name?: string; height?: number }) {
  const seriesName = name ?? t('Articles')
  const gradientId = useId().replace(/:/g, '')
  const config = { count: { label: seriesName, color: 'var(--chart-1)' } } satisfies ChartConfig
  return (
    <div role="img" aria-label={t('{name} per day, {days} days', { name: seriesName, days: data.length })}>
      <ChartContainer config={config} className="aspect-auto w-full" style={{ height }}>
        <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor="var(--color-count)" stopOpacity={0.35} />
              <stop offset="95%" stopColor="var(--color-count)" stopOpacity={0.03} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="day" tickFormatter={formatDay} tickLine={false} axisLine={false} tickMargin={8} minTickGap={28} />
          <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={40} />
          <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="dot" labelFormatter={dayLabel} />} />
          <Area
            type="monotone"
            dataKey="count"
            stroke="var(--color-count)"
            strokeWidth={2}
            fill={`url(#${gradientId})`}
            activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--card)' }}
          />
        </AreaChart>
      </ChartContainer>
    </div>
  )
}

/** Several series over time (identity): fixed-order hues, legend, crosshair tooltip. */
export function MultiLineChart({
  data,
  keys,
  colors,
  height = 260,
  labelFor = (k) => k,
}: {
  data: SeriesPoint[]
  keys: string[]
  colors: Record<string, string>
  height?: number
  labelFor?: (key: string) => string
}) {
  const config = seriesConfig(keys, colors, labelFor)
  const rows = data.map((p) => ({ day: p.day, ...Object.fromEntries(keys.map((k, i) => [`s${i}`, p.values[k] ?? 0])) }))
  return (
    <div>
      <div role="img" aria-label={t('Daily counts for {names}', { names: keys.map(labelFor).join(', ') })}>
        <ChartContainer config={config} className="aspect-auto w-full" style={{ height }}>
          <LineChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
            <CartesianGrid vertical={false} />
            <XAxis dataKey="day" tickFormatter={formatDay} tickLine={false} axisLine={false} tickMargin={8} minTickGap={28} />
            <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={40} />
            <ChartTooltip content={<ChartTooltipContent indicator="line" labelFormatter={dayLabel} />} />
            {keys.map((_, i) => (
              <Line
                key={i}
                type="monotone"
                dataKey={`s${i}`}
                stroke={`var(--color-s${i})`}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--card)' }}
              />
            ))}
          </LineChart>
        </ChartContainer>
      </div>
      <Legend items={keys.map((k) => ({ label: labelFor(k), color: colors[k] }))} />
    </div>
  )
}

export function Legend({ items }: { items: { label: string; color: string }[] }) {
  return (
    <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <span className="inline-block h-0.5 w-3 rounded-full" style={{ background: i.color, height: 3 }} aria-hidden="true" />
          {i.label}
        </li>
      ))}
    </ul>
  )
}

/** Ranked magnitudes as plain HTML bars: readable, keyboard-free, screen-reader friendly. */
export function BarList({
  items,
  format = (s) => s,
  max,
  emptyText,
}: {
  items: NameCount[]
  format?: (name: string) => string
  max?: number
  emptyText?: string
}) {
  if (!items.length) return <p className="py-6 text-center text-sm text-muted-foreground">{emptyText ?? t('No data in this period.')}</p>
  const top = max ?? Math.max(...items.map((i) => i.count), 1)
  return (
    <ul className="space-y-2.5">
      {items.map((i) => (
        <li key={i.name} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1">
          <span className="truncate text-sm" title={format(i.name)}>
            {format(i.name)}
          </span>
          <span className="text-sm font-medium tabular-nums">{formatNumber(i.count)}</span>
          <div className="col-span-2 h-2 rounded-full bg-muted" aria-hidden="true">
            <div className="h-2 rounded-full bg-[var(--chart-1)]" style={{ width: `${Math.max(2, (i.count / top) * 100)}%` }} />
          </div>
        </li>
      ))}
    </ul>
  )
}

const TONES = [
  { key: 'positive', color: 'var(--positive)' },
  { key: 'neutral', color: 'var(--neutral-tone)' },
  { key: 'negative', color: 'var(--negative)' },
] as const

/** Diverging composition: positive | neutral (gray midpoint) | negative, with 2px gaps. */
export function SentimentBar({ counts, label }: { counts: Record<string, number>; label: string }) {
  const total = TONES.reduce((s, x) => s + (counts[x.key] ?? 0), 0)
  if (!total) return <div className="h-3 rounded-full bg-muted" aria-label={t('{label}: no sentiment data', { label })} />
  const summary = TONES.map((x) => `${sentimentLabel(x.key)} ${Math.round(((counts[x.key] ?? 0) / total) * 100)}%`).join(', ')
  return (
    <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={`${label}: ${summary}`} title={summary}>
      {TONES.map((x) =>
        counts[x.key] ? (
          <div key={x.key} style={{ width: `${(counts[x.key] / total) * 100}%`, background: x.color }} />
        ) : null,
      )}
    </div>
  )
}

export function SentimentLegend() {
  return <Legend items={TONES.map((x) => ({ label: sentimentLabel(x.key), color: x.color }))} />
}

/** Horizontal bars for a ranked list, with a hover tooltip (shadcn chart). */
export function HBarChart({
  items,
  name,
  format = (s) => s,
}: {
  items: NameCount[]
  name: string
  format?: (name: string) => string
}) {
  if (!items.length) return <p className="py-6 text-center text-sm text-muted-foreground">{t('No data in this period.')}</p>
  const config = { count: { label: name, color: 'var(--chart-1)' } } satisfies ChartConfig
  const rows = items.map((i) => ({ label: format(i.name), count: i.count }))
  return (
    <ChartContainer config={config} className="aspect-auto w-full" style={{ height: Math.max(120, rows.length * 36 + 16) }}>
      <BarChart data={rows} layout="vertical" margin={{ top: 0, right: 40, bottom: 0, left: 0 }} barCategoryGap={8}>
        <CartesianGrid horizontal={false} />
        <YAxis dataKey="label" type="category" tickLine={false} axisLine={false} width={150} tickMargin={6} />
        <XAxis type="number" dataKey="count" hide allowDecimals={false} />
        <ChartTooltip cursor={false} content={<ChartTooltipContent indicator="dot" />} />
        <Bar
          dataKey="count"
          fill="var(--color-count)"
          radius={4}
          maxBarSize={24}
          label={{ position: 'right', className: 'fill-foreground text-xs tabular-nums', formatter: (v: unknown) => formatNumber(Number(v)) }}
        />
      </BarChart>
    </ChartContainer>
  )
}

/** Stacked bars per run: new articles (bottom) and duplicates skipped (top), 2px surface gap. */
export function StackedRunsChart({
  data,
  height = 220,
}: {
  data: { label: string; detail: string; inserted: number; duplicates: number }[]
  height?: number
}) {
  const config = {
    inserted: { label: t('New articles'), color: 'var(--chart-1)' },
    duplicates: { label: t('Duplicates skipped'), color: 'var(--chart-2)' },
  } satisfies ChartConfig
  return (
    <div>
      <ChartContainer config={config} className="aspect-auto w-full" style={{ height }}>
        <BarChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
          <CartesianGrid vertical={false} />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} minTickGap={16} />
          <YAxis tickLine={false} axisLine={false} allowDecimals={false} width={40} />
          <ChartTooltip
            cursor={{ fill: 'var(--muted)', opacity: 0.5 }}
            content={
              <ChartTooltipContent
                className="min-w-48"
                labelFormatter={(_, payload) => (payload?.[0]?.payload as { detail?: string } | undefined)?.detail ?? ''}
              />
            }
          />
          <Bar dataKey="inserted" stackId="a" fill="var(--color-inserted)" stroke="var(--card)" strokeWidth={1} radius={[0, 0, 4, 4]} maxBarSize={28} />
          <Bar dataKey="duplicates" stackId="a" fill="var(--color-duplicates)" stroke="var(--card)" strokeWidth={1} radius={[4, 4, 0, 0]} maxBarSize={28} />
        </BarChart>
      </ChartContainer>
      <Legend items={[
        { label: t('New articles'), color: 'var(--chart-1)' },
        { label: t('Duplicates skipped'), color: 'var(--chart-2)' },
      ]} />
    </div>
  )
}
