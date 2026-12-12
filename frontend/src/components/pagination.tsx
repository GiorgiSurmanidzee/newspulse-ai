import { ChevronLeft, ChevronRight } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { formatNumber } from '@/lib/format'

export function Pagination({
  page,
  pages,
  total,
  onPage,
  noun = 'results',
}: {
  page: number
  pages: number
  total: number
  onPage: (page: number) => void
  noun?: string
}) {
  if (pages <= 1) return <p className="mt-4 text-sm text-muted-foreground">{formatNumber(total)} {noun}</p>
  return (
    <nav aria-label="Pagination" className="mt-4 flex items-center justify-between gap-2">
      <p className="text-sm text-muted-foreground" aria-live="polite">
        Page {page} of {pages} · {formatNumber(total)} {noun}
      </p>
      <div className="flex gap-2">
        <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft aria-hidden="true" /> Previous
        </Button>
        <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          Next <ChevronRight aria-hidden="true" />
        </Button>
      </div>
    </nav>
  )
}
