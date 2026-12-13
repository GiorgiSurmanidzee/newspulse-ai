import { ChevronLeft, ChevronRight } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { formatNumber } from '@/lib/format'
import { t } from '@/lib/i18n'

export function Pagination({
  page,
  pages,
  total,
  onPage,
  noun,
}: {
  page: number
  pages: number
  total: number
  onPage: (page: number) => void
  noun?: string
}) {
  const count = t('{n} {noun}', { n: formatNumber(total), noun: noun ?? t('results') })
  if (pages <= 1) return <p className="mt-4 text-sm text-muted-foreground">{count}</p>
  return (
    <nav aria-label={t('Pagination')} className="mt-4 flex items-center justify-between gap-2">
      <p className="text-sm text-muted-foreground" aria-live="polite">
        {t('Page {page} of {pages}', { page, pages })}, {count}
      </p>
      <div className="flex gap-2">
        <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)}>
          <ChevronLeft aria-hidden="true" /> {t('Previous')}
        </Button>
        <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)}>
          {t('Next')} <ChevronRight aria-hidden="true" />
        </Button>
      </div>
    </nav>
  )
}
