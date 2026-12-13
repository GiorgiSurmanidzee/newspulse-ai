import { Archive, Clock, Layers, Radio } from 'lucide-react'
import { Link } from 'react-router'

import { CategoryBadge, SummaryLabel } from '@/components/badges'
import { Badge } from '@/components/ui/badge'
import { formatDateTime, formatDay, formatNumber, formatRelative } from '@/lib/format'
import { getLang, t } from '@/lib/i18n'
import { storyOverview, storyTitle, stripCitations } from '@/lib/stories'
import type { DailyCount, StoryListItem, StoryRef, StoryStatus } from '@/lib/types'

const STATUS: Record<StoryStatus, { label: string; hint: string; icon: typeof Radio; variant: 'info' | 'neutral' | 'outline' }> = {
  developing: { label: 'Developing', hint: 'New articles in the last 12 hours', icon: Radio, variant: 'info' },
  stable: { label: 'Stable', hint: 'No new articles for 12 to 72 hours', icon: Clock, variant: 'neutral' },
  ended: { label: 'Ended', hint: 'No new articles for more than 72 hours', icon: Archive, variant: 'outline' },
}

/** Rule-based state from the age of the latest article: icon + word, never colour alone. */
export function StoryStatusBadge({ status }: { status: StoryStatus }) {
  const s = STATUS[status]
  return (
    <Badge variant={s.variant} className="gap-1" title={t(s.hint)}>
      <s.icon aria-hidden="true" /> {t(s.label)}
    </Badge>
  )
}

export function coverageLine(articles: number, publishers: number) {
  return publishers === 1
    ? t('{a} articles, 1 publisher', { a: formatNumber(articles) })
    : t('{a} articles, {p} publishers', { a: formatNumber(articles), p: formatNumber(publishers) })
}

/** Seven small bars, one per Tbilisi day. Values are in the accessible name. */
export function Sparkline({ data, className }: { data: DailyCount[]; className?: string }) {
  const top = Math.max(1, ...data.map((d) => d.count))
  const label = t('Articles per day, last {n} days: {values}', {
    n: data.length,
    values: data.map((d) => `${formatDay(d.day)} ${d.count}`).join(', '),
  })
  return (
    <div role="img" aria-label={label} title={label} className={`flex h-8 items-end gap-0.5 ${className ?? ''}`}>
      {data.map((d) => (
        <span
          key={d.day}
          className={d.count ? 'w-1.5 rounded-t-[2px] bg-[var(--chart-1)]' : 'h-px w-1.5 bg-border'}
          style={d.count ? { height: `${Math.max(12, (d.count / top) * 100)}%` } : undefined}
        />
      ))}
    </div>
  )
}

/** "Part of a story" link shown on articles that belong to a story with 2+ articles. */
export function StoryLink({ story, className }: { story: StoryRef; className?: string }) {
  return (
    <Link
      to={`/stories/${story.id}`}
      className={`inline-flex min-w-0 items-center gap-1 text-xs font-medium text-link hover:underline ${className ?? ''}`}
    >
      <Layers className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="truncate">
        {story.source_count > 1
          ? t('Story covered by {n} publishers', { n: story.source_count })
          : t('Story with {n} articles', { n: story.article_count })}
      </span>
    </Link>
  )
}

/** List entry: status and coverage, title (AI title when analysed), short overview, publishers, activity. */
export function StoryRow({ story }: { story: StoryListItem }) {
  const lang = getLang()
  const title = storyTitle(story, lang)
  const overview = storyOverview(story, lang)
  return (
    <article className="rounded-xl border bg-card px-5 py-4 shadow-[0_1px_2px_rgb(16_24_40/0.04)] transition-colors hover:border-primary/30">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
        <StoryStatusBadge status={story.status} />
        {story.category && <CategoryBadge category={story.category} />}
        <span className="text-xs font-medium text-text-secondary tabular-nums">{coverageLine(story.article_count, story.source_count)}</span>
      </div>
      <div className="mt-2 flex gap-4">
        <div className="min-w-0 flex-1">
          <h3 className="text-headline [overflow-wrap:anywhere]" lang={title.lang}>
            <Link to={`/stories/${story.id}`} className="hover:text-primary focus-visible:underline">
              {title.text}
            </Link>
          </h3>
          {overview && (
            <div className="mt-2.5 border-l-2 border-ai/35 pl-3">
              <SummaryLabel method="llm" modelVersion={story.ai?.model_version} subject={title.text} />
              <p className="mt-0.5 line-clamp-2 text-sm leading-relaxed text-body [overflow-wrap:anywhere]" lang={overview.lang}>
                {stripCitations(overview.text)}
              </p>
            </div>
          )}
        </div>
        <Sparkline data={story.activity} className="hidden shrink-0 sm:flex" />
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-x-4 gap-y-2">
        <ul className="flex min-w-0 flex-wrap gap-1.5" aria-label={t('Publishers')}>
          {story.publishers.map((p) => (
            <li key={p.publisher}>
              <Badge variant="outline" className="gap-1 text-text-secondary">
                {p.name}
                <span className="tabular-nums opacity-70">{p.article_count}</span>
              </Badge>
            </li>
          ))}
        </ul>
        <p className="text-meta">
          <time dateTime={story.first_published_at} title={formatDateTime(story.first_published_at)}>
            {formatDateTime(story.first_published_at)}
          </time>
          {' – '}
          <time dateTime={story.last_published_at} title={formatDateTime(story.last_published_at)}>
            {formatRelative(story.last_published_at)}
          </time>
        </p>
      </div>
    </article>
  )
}

/** Compact entry for the Overview card. */
export function StoryListRow({ story, className = 'py-3 first:pt-0 last:pb-0' }: { story: StoryListItem; className?: string }) {
  const title = storyTitle(story, getLang())
  return (
    <li className={className}>
      <div className="flex items-center justify-between gap-3">
        <span className="text-xs font-medium text-text-secondary tabular-nums">{coverageLine(story.article_count, story.source_count)}</span>
        <StoryStatusBadge status={story.status} />
      </div>
      <Link
        to={`/stories/${story.id}`}
        lang={title.lang}
        className="mt-1 line-clamp-2 text-sm leading-snug font-medium [overflow-wrap:anywhere] hover:text-primary focus-visible:underline"
      >
        {title.text}
      </Link>
      <p className="mt-1 truncate text-meta">{story.publishers.map((p) => p.name).join(', ')}</p>
    </li>
  )
}
