// Display helpers. All dates are shown in Tbilisi time, the market this tool monitors,
// in the interface language chosen by the visitor.
import { getLang, t, type Lang } from './i18n'

export const TIMEZONE = 'Asia/Tbilisi'

const LOCALE: Record<Lang, string> = { ka: 'ka-GE', en: 'en-GB' }

type Formatters = {
  date: Intl.DateTimeFormat
  dateTime: Intl.DateTimeFormat
  day: Intl.DateTimeFormat
  longDay: Intl.DateTimeFormat
  number: Intl.NumberFormat
  relative: Intl.RelativeTimeFormat
}
const cache = new Map<Lang, Formatters>()

function fmt(): Formatters {
  const lang = getLang()
  let f = cache.get(lang)
  if (!f) {
    const loc = LOCALE[lang]
    f = {
      date: new Intl.DateTimeFormat(loc, { timeZone: TIMEZONE, day: 'numeric', month: 'short', year: 'numeric' }),
      dateTime: new Intl.DateTimeFormat(loc, { timeZone: TIMEZONE, day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }),
      day: new Intl.DateTimeFormat(loc, { timeZone: 'UTC', day: 'numeric', month: 'short' }),
      longDay: new Intl.DateTimeFormat(loc, { timeZone: TIMEZONE, weekday: 'long', day: 'numeric', month: 'long' }),
      number: new Intl.NumberFormat(lang === 'ka' ? 'ka-GE' : 'en-US'),
      relative: new Intl.RelativeTimeFormat(lang, { numeric: 'auto' }),
    }
    cache.set(lang, f)
  }
  return f
}

// Georgian names are spelled out here: many browsers ship without Georgian locale data
// and would silently fall back to English.
const KA_MONTHS = ['იანვარი', 'თებერვალი', 'მარტი', 'აპრილი', 'მაისი', 'ივნისი', 'ივლისი', 'აგვისტო', 'სექტემბერი', 'ოქტომბერი', 'ნოემბერი', 'დეკემბერი']
const KA_MONTHS_SHORT = ['იან', 'თებ', 'მარ', 'აპრ', 'მაი', 'ივნ', 'ივლ', 'აგვ', 'სექ', 'ოქტ', 'ნოე', 'დეკ']
const KA_WEEKDAYS = ['კვირა', 'ორშაბათი', 'სამშაბათი', 'ოთხშაბათი', 'ხუთშაბათი', 'პარასკევი', 'შაბათი']

/** Calendar parts of a moment in a time zone (numbers, locale-independent). */
function parts(d: Date, timeZone: string) {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat('en-US', { timeZone, year: 'numeric', month: 'numeric', day: 'numeric', weekday: 'short', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
      .formatToParts(d)
      .map((x) => [x.type, x.value]),
  )
  const weekday = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(p.weekday)
  return { year: Number(p.year), month: Number(p.month) - 1, day: Number(p.day), weekday, time: `${p.hour}:${p.minute}` }
}

const ka = () => getLang() === 'ka'

/** Calendar day (YYYY-MM-DD) of a moment in Tbilisi. */
export function tbilisiDay(iso: string): string {
  const p = parts(new Date(iso), TIMEZONE)
  return `${p.year}-${String(p.month + 1).padStart(2, '0')}-${String(p.day).padStart(2, '0')}`
}

export function formatDate(iso: string) {
  if (!ka()) return fmt().date.format(new Date(iso))
  const p = parts(new Date(iso), TIMEZONE)
  return `${p.day} ${KA_MONTHS_SHORT[p.month]}. ${p.year}`
}
export function formatDateTime(iso: string) {
  if (!ka()) return fmt().dateTime.format(new Date(iso))
  const p = parts(new Date(iso), TIMEZONE)
  return `${p.day} ${KA_MONTHS_SHORT[p.month]}., ${p.time}`
}
export const formatTime = (iso: string) => parts(new Date(iso), TIMEZONE).time
/** "Saturday, 13 December" / "შაბათი, 13 დეკემბერი", in Tbilisi time. */
export function formatLongDay(d: Date = new Date()) {
  if (!ka()) return fmt().longDay.format(d)
  const p = parts(d, TIMEZONE)
  return `${KA_WEEKDAYS[p.weekday]}, ${p.day} ${KA_MONTHS[p.month]}`
}
/** For calendar days ("2026-12-11") that carry no time zone. */
export function formatDay(day: string) {
  if (!ka()) return fmt().day.format(new Date(`${day}T00:00:00Z`))
  const p = parts(new Date(`${day}T12:00:00Z`), 'UTC')
  return `${p.day} ${KA_MONTHS_SHORT[p.month]}.`
}
export const formatNumber = (n: number) => fmt().number.format(n)

export function formatRelative(iso: string, now: number = Date.now()): string {
  const seconds = Math.round((new Date(iso).getTime() - now) / 1000)
  const abs = Math.abs(seconds)
  if (abs < 60) return t('just now')
  const [value, unit] =
    abs < 3600 ? [Math.round(abs / 60), 'minute'] : abs < 86400 ? [Math.round(abs / 3600), 'hour'] : [Math.round(abs / 86400), 'day']
  if (abs >= 86400 * 7) return formatDate(iso)
  if (ka()) {
    const word = { minute: 'წუთის', hour: 'საათის', day: 'დღის' }[unit as 'minute' | 'hour' | 'day']
    return seconds < 0 ? `${value} ${word} წინ` : `${value} ${word} შემდეგ`
  }
  return fmt().relative.format(seconds < 0 ? -value : value, unit as Intl.RelativeTimeFormatUnit)
}

export function formatDuration(ms: number | null): string {
  if (ms === null) return '—'
  if (ms < 1000) return t('{n} ms', { n: ms })
  const s = ms / 1000
  if (s < 60) return t('{n} s', { n: s.toFixed(1) })
  return t('{m} min {s} s', { m: Math.floor(s / 60), s: Math.round(s % 60) })
}

const CATEGORY_LABELS: Record<string, string> = {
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
export const categoryLabel = (c: string | null | undefined) => (c ? t(CATEGORY_LABELS[c] ?? c) : t('Uncategorized'))

const LANGUAGE_LABELS: Record<string, string> = { ka: 'Georgian', en: 'English', ru: 'Russian' }
export const languageLabel = (l: string) => t(LANGUAGE_LABELS[l] ?? l)

const SENTIMENT_LABELS: Record<string, string> = { positive: 'Positive', neutral: 'Neutral', negative: 'Negative' }
export const sentimentLabel = (s: string) => t(SENTIMENT_LABELS[s] ?? s)

/** Short model name for labels: "qwen3.5-4b-q4_k_m|minilm|article-v3" -> "qwen3.5-4b-q4_k_m". */
export const modelName = (version: string | null | undefined) => (version ? version.split('|')[0] : t('unknown model'))
