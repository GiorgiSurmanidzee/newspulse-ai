// Pure helpers for Story Intelligence views (tested in test/stories.test.ts).
import { tbilisiDay } from './format'
import type { Lang } from './i18n'
import type { StoryAnalysis, StoryContent, StoryListItem, StoryTimelineEntry } from './types'

const other = (lang: Lang): Lang => (lang === 'ka' ? 'en' : 'ka')

/** Timeline entries grouped by Tbilisi day, oldest day first, entries oldest first. */
export function groupByDay(entries: StoryTimelineEntry[]): { day: string; entries: StoryTimelineEntry[] }[] {
  const sorted = [...entries].sort((a, b) => a.published_at.localeCompare(b.published_at) || a.article_id - b.article_id)
  const groups: { day: string; entries: StoryTimelineEntry[] }[] = []
  for (const e of sorted) {
    const day = tbilisiDay(e.published_at)
    const last = groups[groups.length - 1]
    if (last?.day === day) last.entries.push(e)
    else groups.push({ day, entries: [e] })
  }
  return groups
}

export interface PublisherCoverage {
  publisher: string
  name: string
  entries: StoryTimelineEntry[]
  first: string
  latest: string
  languages: string[]
}

/** One group per publisher (editions of one outlet together), earliest reporter first. */
export function byPublisher(entries: StoryTimelineEntry[]): PublisherCoverage[] {
  const map = new Map<string, PublisherCoverage>()
  for (const e of [...entries].sort((a, b) => a.published_at.localeCompare(b.published_at))) {
    const g = map.get(e.publisher)
    if (g) {
      g.entries.push(e)
      g.latest = e.published_at
      if (!g.languages.includes(e.language)) g.languages.push(e.language)
    } else {
      map.set(e.publisher, {
        publisher: e.publisher,
        name: e.publisher_name,
        entries: [e],
        first: e.published_at,
        latest: e.published_at,
        languages: [e.language],
      })
    }
  }
  return [...map.values()].sort((a, b) => a.first.localeCompare(b.first) || a.name.localeCompare(b.name))
}

/** The analysis in the interface language, else the other one (flagged as a fallback). */
export function contentFor(
  analysis: StoryAnalysis,
  lang: Lang,
): { content: StoryContent; lang: Lang; fallback: boolean } | null {
  const own = analysis.content[lang]
  if (own) return { content: own, lang, fallback: false }
  const alt = analysis.content[other(lang)]
  return alt ? { content: alt, lang: other(lang), fallback: true } : null
}

/** AI title in the interface language (or the other one), else the rule-chosen headline. */
export function storyTitle(item: StoryListItem, lang: Lang): { text: string; lang?: Lang; ai: boolean } {
  for (const l of [lang, other(lang)]) {
    const text = item.ai?.title[l]
    if (text) return { text, lang: l, ai: true }
  }
  return { text: item.headline, ai: false }
}

export function storyOverview(item: StoryListItem, lang: Lang): { text: string; lang: Lang } | null {
  for (const l of [lang, other(lang)]) {
    const text = item.ai?.overview[l]
    if (text) return { text, lang: l }
  }
  return null
}

/** Citation markers removed, for short previews where links would be noise. */
export const stripCitations = (text: string) => text.replace(/\s*\[\d+(?:\s*,\s*\d+)*\]/g, '').trim()
