import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { t } from '@/lib/i18n'

const PERIODS = [
  { value: '7', label: '7 days' },
  { value: '30', label: '30 days' },
  { value: '90', label: '90 days' },
]

/** Segmented 7 / 30 / 90 day switch. */
export function PeriodToggle({ value, onChange }: { value: string; onChange: (days: string) => void }) {
  return (
    <ToggleGroup
      type="single"
      variant="outline"
      size="sm"
      value={value}
      onValueChange={(v) => v && onChange(v)}
      aria-label={t('Period')}
      className="bg-card"
    >
      {PERIODS.map((p) => (
        <ToggleGroupItem key={p.value} value={p.value} className="px-3">
          {t(p.label)}
        </ToggleGroupItem>
      ))}
    </ToggleGroup>
  )
}
