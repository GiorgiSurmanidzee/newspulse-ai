import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { Card } from '@/components/ui/card'
import { cn } from '@/lib/utils'

export type Tone = 'success' | 'warning' | 'error' | 'neutral'

const TONE_DOT: Record<Tone, string> = {
  success: 'bg-success',
  warning: 'bg-warning',
  error: 'bg-destructive',
  neutral: 'bg-neutral-tone',
}

/**
 * A headline figure: label, the number, then the period it covers. `tone` marks a real
 * status (for example the collection success rate) and is always paired with `toneLabel`,
 * so the state never depends on colour alone.
 */
export function StatTile({
  label,
  value,
  hint,
  icon: Icon,
  tone,
  toneLabel,
}: {
  label: string
  value: ReactNode
  hint?: ReactNode
  icon: LucideIcon
  tone?: Tone
  toneLabel?: string
}) {
  return (
    <Card className="gap-0 px-5 py-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm font-medium text-text-secondary">{label}</p>
        <Icon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
      </div>
      <p className="mt-2 text-kpi">{value}</p>
      <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1">
        {tone && toneLabel && (
          <span className="inline-flex items-center gap-1.5 text-xs font-medium text-text-secondary">
            <span className={cn('size-2 rounded-full', TONE_DOT[tone])} aria-hidden="true" />
            {toneLabel}
          </span>
        )}
        {hint && <p className="text-meta">{hint}</p>}
      </div>
    </Card>
  )
}
