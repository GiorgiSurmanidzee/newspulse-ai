import { Table2 } from 'lucide-react'
import { useId, useState, type ReactNode } from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { formatDay, formatNumber } from '@/lib/format'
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

const AXIS = { fontSize: 12, fill: 'var(--muted-foreground)' }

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
          <Button
            variant="ghost"
            size="sm"
            aria-pressed={showTable}
            aria-controls={id}
            onClick={() => setShowTable((v) => !v)}
          >
            <Table2 aria-hidden="true" />
            {showTable ? 'Chart' : 'Table'}
            <span className="sr-only"> view of {title}</span>
          </Button>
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

function ChartTooltip({ active, payload, label }: { active?: boolean; payload?: { name: string; value: number; color: string }[]; label?: string }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-md border bg-popover px-3 py-2 text-xs shadow-md">
      <p className="mb-1 font-medium">{label ? formatDay(label) : ''}</p>
      {payload.map((p) => (
        <p key={p.name} className="flex items-center gap-2">
          <span className="inline-block size-2 rounded-full" style={{ background: p.color }} aria-hidden="true" />
          <span className="text-muted-foreground">{p.name}</span>
          <span className="ml-auto font-medium tabular-nums">{formatNumber(p.value)}</span>
        </p>
      ))}
    </div>
  )
}

/** One series over time (magnitude): a single-hue area. */
export function VolumeChart({ data, name = 'Articles', height = 220 }: { data: DailyCount[]; name?: string; height?: number }) {
  const gradientId = useId().replace(/:/g, '')
  return (
    <div style={{ height }} role="img" aria-label={`${name} per day, ${data.length} days`}>
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
          <defs>
            <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--chart-1)" stopOpacity={0.25} />
              <stop offset="100%" stopColor="var(--chart-1)" stopOpacity={0.02} />
            </linearGradient>
          </defs>
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="day" tickFormatter={formatDay} tick={AXIS} tickLine={false} axisLine={false} minTickGap={24} />
          <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} width={40} />
          <Tooltip content={<ChartTooltip />} cursor={{ stroke: 'var(--muted-foreground)', strokeDasharray: '3 3' }} />
          <Area
            type="monotone"
            dataKey="count"
            name={name}
            stroke="var(--chart-1)"
            strokeWidth={2}
            fill={`url(#${gradientId})`}
            activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--card)' }}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Several series over time (identity): fixed-order hues, legend, crosshair tooltip. */
export function MultiLineChart({
  data,
  keys,
  colors,
  height = 260,
}: {
  data: SeriesPoint[]
  keys: string[]
  colors: Record<string, string>
  height?: number
}) {
  const rows = data.map((p) => ({ day: p.day, ...p.values }))
  return (
    <div>
      <div style={{ height }} role="img" aria-label={`Daily counts for ${keys.join(', ')}`}>
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: -16 }}>
            <CartesianGrid vertical={false} stroke="var(--border)" />
            <XAxis dataKey="day" tickFormatter={formatDay} tick={AXIS} tickLine={false} axisLine={false} minTickGap={24} />
            <YAxis allowDecimals={false} tick={AXIS} tickLine={false} axisLine={false} width={40} />
            <Tooltip content={<ChartTooltip />} cursor={{ stroke: 'var(--muted-foreground)', strokeDasharray: '3 3' }} />
            {keys.map((k) => (
              <Line
                key={k}
                type="monotone"
                dataKey={k}
                name={k}
                stroke={colors[k]}
                strokeWidth={2}
                dot={false}
                activeDot={{ r: 4, strokeWidth: 2, stroke: 'var(--card)' }}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      </div>
      <Legend items={keys.map((k) => ({ label: k, color: colors[k] }))} />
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
  emptyText = 'No data in this period.',
}: {
  items: NameCount[]
  format?: (name: string) => string
  max?: number
  emptyText?: string
}) {
  if (!items.length) return <p className="py-6 text-center text-sm text-muted-foreground">{emptyText}</p>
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
  { key: 'positive', label: 'Positive', color: 'var(--positive)' },
  { key: 'neutral', label: 'Neutral', color: 'var(--neutral-tone)' },
  { key: 'negative', label: 'Negative', color: 'var(--negative)' },
] as const

/** Diverging composition: positive | neutral (gray midpoint) | negative, with 2px gaps. */
export function SentimentBar({ counts, label }: { counts: Record<string, number>; label: string }) {
  const total = TONES.reduce((s, t) => s + (counts[t.key] ?? 0), 0)
  if (!total) return <div className="h-3 rounded-full bg-muted" aria-label={`${label}: no sentiment data`} />
  const summary = TONES.map((t) => `${t.label} ${Math.round(((counts[t.key] ?? 0) / total) * 100)}%`).join(', ')
  return (
    <div className="flex h-3 gap-0.5 overflow-hidden rounded-full" role="img" aria-label={`${label}: ${summary}`} title={summary}>
      {TONES.map((t) =>
        counts[t.key] ? (
          <div key={t.key} style={{ width: `${(counts[t.key] / total) * 100}%`, background: t.color }} />
        ) : null,
      )}
    </div>
  )
}

export function SentimentLegend() {
  return <Legend items={TONES.map((t) => ({ label: t.label, color: t.color }))} />
}
