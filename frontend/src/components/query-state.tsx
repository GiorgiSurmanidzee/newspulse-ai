import type { UseQueryResult } from '@tanstack/react-query'
import { AlertTriangle, Inbox, RefreshCw } from 'lucide-react'
import { useEffect, useState, type ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { Skeleton } from '@/components/ui/skeleton'
import { ApiError } from '@/lib/api'
import { t } from '@/lib/i18n'

/** Render-prop wrapper that gives every data view the same loading, error and empty states. */
export function QueryState<T>({
  query,
  children,
  isEmpty,
  empty,
  loading,
  label,
}: {
  query: UseQueryResult<T>
  children: (data: T) => ReactNode
  isEmpty?: (data: T) => boolean
  empty?: ReactNode
  loading?: ReactNode
  label: string
}) {
  if (query.isPending) return <>{loading ?? <LoadingBlock label={label} />}</>
  if (query.isError) return <ErrorBlock error={query.error} onRetry={() => query.refetch()} label={label} />
  if (isEmpty?.(query.data)) return <>{empty ?? <EmptyBlock title={t('Nothing here yet: {label}', { label })} />}</>
  return <>{children(query.data)}</>
}

export function LoadingBlock({ label, rows = 3 }: { label: string; rows?: number }) {
  const slow = useSlow()
  return (
    <div role="status" aria-live="polite" aria-busy="true" className="space-y-3">
      <span className="sr-only">{t('Loading: {label}…', { label })}</span>
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} className="h-16 w-full" />
      ))}
      {slow && <ColdStartNote />}
    </div>
  )
}

export function ColdStartNote() {
  return (
    <p className="text-sm text-muted-foreground">
      {t('The API runs on a free plan and sleeps when idle. The first request can take up to a minute while it wakes up.')}
    </p>
  )
}

function useSlow(ms = 4000) {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    const id = setTimeout(() => setSlow(true), ms)
    return () => clearTimeout(id)
  }, [ms])
  return slow
}

export function ErrorBlock({ error, onRetry, label }: { error: unknown; onRetry?: () => void; label: string }) {
  const message =
    error instanceof ApiError ? error.message : t('Something went wrong while loading this data.')
  const notFound = error instanceof ApiError && error.status === 404
  return (
    <div role="alert" className="flex flex-col items-start gap-3 rounded-lg border border-destructive/30 bg-destructive/5 p-4">
      <div className="flex items-center gap-2 font-medium text-destructive">
        <AlertTriangle className="size-4" aria-hidden="true" />
        {notFound ? t('Not found: {label}', { label }) : t('Could not load: {label}', { label })}
      </div>
      <p className="text-sm text-foreground/80">{message}</p>
      {onRetry && !notFound && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RefreshCw aria-hidden="true" /> {t('Try again')}
        </Button>
      )}
    </div>
  )
}

export function EmptyBlock({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed p-8 text-center">
      <Inbox className="size-6 text-muted-foreground" aria-hidden="true" />
      <p className="font-medium">{title}</p>
      {children && <div className="max-w-md text-sm text-muted-foreground">{children}</div>}
    </div>
  )
}

