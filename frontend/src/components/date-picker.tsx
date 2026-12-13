import { CalendarIcon, X } from 'lucide-react'
import { useState } from 'react'
import { enUS, ka } from 'react-day-picker/locale'

import { Button } from '@/components/ui/button'
import { Calendar } from '@/components/ui/calendar'
import { Label } from '@/components/ui/label'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { formatDate } from '@/lib/format'
import { getLang, t } from '@/lib/i18n'
import { cn } from '@/lib/utils'

// Values are calendar days "YYYY-MM-DD" (Tbilisi), as in the URL and the API.
const toDate = (day: string) => {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y, m - 1, d)
}
const toDay = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`

/** shadcn date picker: a button that opens a Calendar in a Popover. */
export function DatePicker({
  id,
  label,
  value,
  onChange,
  min,
  max,
}: {
  id: string
  label: string
  value: string
  onChange: (day: string) => void
  min?: string
  max?: string
}) {
  const [open, setOpen] = useState(false)
  const [today] = useState(() => new Date())
  const selected = value ? toDate(value) : undefined
  const disabled = [
    ...(min ? [{ before: toDate(min) }] : []),
    ...(max ? [{ after: toDate(max) }] : []),
    { after: today },
  ]
  return (
    <div className="flex min-w-0 flex-col gap-2">
      <Label htmlFor={id} className="text-sm font-medium">
        {label}
      </Label>
      <div className="relative">
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger asChild>
            <Button
              id={id}
              variant="outline"
              className={cn('w-full justify-start bg-card font-normal', value ? 'pr-8' : 'text-muted-foreground')}
            >
              <CalendarIcon aria-hidden="true" />
              <span className="truncate">{value ? formatDate(`${value}T12:00:00Z`) : t('Any date')}</span>
            </Button>
          </PopoverTrigger>
          <PopoverContent className="w-auto p-0" align="start">
            <Calendar
              mode="single"
              locale={getLang() === 'ka' ? ka : enUS}
              selected={selected}
              defaultMonth={selected}
              captionLayout="dropdown"
              disabled={disabled}
              onSelect={(d) => {
                onChange(d ? toDay(d) : '')
                setOpen(false)
              }}
            />
          </PopoverContent>
        </Popover>
        {value && (
          <button
            type="button"
            onClick={() => onChange('')}
            aria-label={t('Clear {label}', { label })}
            className="absolute top-1/2 right-2 -translate-y-1/2 rounded-sm p-0.5 text-muted-foreground hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        )}
      </div>
    </div>
  )
}
