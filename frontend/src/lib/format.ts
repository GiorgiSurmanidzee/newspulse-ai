// Display helpers. All dates are shown in Tbilisi time, the market this tool monitors.

export const TIMEZONE = 'Asia/Tbilisi'

const dateFmt = new Intl.DateTimeFormat('en-GB', { timeZone: TIMEZONE, day: 'numeric', month: 'short', year: 'numeric' })
const dateTimeFmt = new Intl.DateTimeFormat('en-GB', {
  timeZone: TIMEZONE,
  day: 'numeric',
  month: 'short',
  hour: '2-digit',
  minute: '2-digit',
})
const shortDayFmt = new Intl.DateTimeFormat('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short' })
const numberFmt = new Intl.NumberFormat('en-US')
const relFmt = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })

export const formatDate = (iso: string) => dateFmt.format(new Date(iso))
export const formatDateTime = (iso: string) => dateTimeFmt.format(new Date(iso))
/** For calendar days ("2026-12-11") that carry no time zone. */
export const formatDay = (day: string) => shortDayFmt.format(new Date(`${day}T00:00:00Z`))
export const formatNumber = (n: number) => numberFmt.format(n)

export function formatRelative(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 60) return 'just now'
  if (abs < 3600) return relFmt.format(Math.round(seconds / 60), 'minute')
  if (abs < 86400) return relFmt.format(Math.round(seconds / 3600), 'hour')
  if (abs < 86400 * 7) return relFmt.format(Math.round(seconds / 86400), 'day')
  return formatDate(iso)
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return '—'
  if (ms < 1000) return `${ms} ms`
  const s = ms / 1000
  if (s < 60) return `${s.toFixed(1)} s`
  return `${Math.floor(s / 60)} min ${Math.round(s % 60)} s`
}

export const CATEGORY_LABELS: Record<string, string> = {
  politics: 'Politics',
  economy: 'Economy',
  business: 'Business',
  finance: 'Finance',
  technology: 'Technology',
  society: 'Society',
  world: 'World',
  law: 'Law & Justice',
  health: 'Health',
  energy: 'Energy',
  sports: 'Sports',
  culture: 'Culture',
}
export const CATEGORIES = Object.keys(CATEGORY_LABELS)
export const categoryLabel = (c: string | null | undefined) => (c ? (CATEGORY_LABELS[c] ?? c) : 'Uncategorized')

export const LANGUAGE_LABELS: Record<string, string> = { ka: 'Georgian', en: 'English', ru: 'Russian' }
export const languageLabel = (l: string) => LANGUAGE_LABELS[l] ?? l

/** Short model name for labels: "qwen3.5-4b-q4_k_m|minilm|article-v3" -> "qwen3.5-4b-q4_k_m". */
export const modelName = (version: string | null | undefined) => (version ? version.split('|')[0] : 'unknown model')

export const pluralize = (n: number, one: string, many = `${one}s`) => `${formatNumber(n)} ${n === 1 ? one : many}`
