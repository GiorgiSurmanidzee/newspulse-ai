import { ExternalLink, Tag } from 'lucide-react'
import { Link } from 'react-router'

import { CategoryBadge, SentimentBadge, SummaryLabel } from '@/components/badges'
import { StoryLink } from '@/components/story'
import { Badge } from '@/components/ui/badge'
import { formatDateTime, formatRelative } from '@/lib/format'
import { t, tData } from '@/lib/i18n'
import type { Article } from '@/lib/types'

const langOf = (a: Article) => (a.language === 'ka' ? 'ka' : a.language === 'en' ? 'en' : undefined)

function Meta({ article }: { article: Article }) {
  return (
    <div className="flex min-w-0 items-center gap-2 text-xs text-muted-foreground">
      <span className="truncate font-medium text-foreground/75">{article.source.name}</span>
      <span aria-hidden="true" className="size-1 shrink-0 rounded-full bg-border" />
      <time dateTime={article.published_at} title={formatDateTime(article.published_at)} className="shrink-0">
        {formatRelative(article.published_at)}
      </time>
    </div>
  )
}

function OriginalLink({ article }: { article: Article }) {
  return (
    <a
      href={article.url}
      target="_blank"
      rel="noopener noreferrer"
      title={t('Read at {source}', { source: article.source.name })}
      className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-link hover:underline"
    >
      {t('Original')}
      <ExternalLink className="size-3" aria-hidden="true" />
      <span className="sr-only">
        {t('Read at {source}', { source: article.source.name })} {t('(opens in a new tab)')}
      </span>
    </a>
  )
}

/** Feed card: source and time, headline, a labelled two-line summary, tags, original link. */
export function ArticleCard({ article }: { article: Article }) {
  const a = article.analysis
  const lang = langOf(article)
  const summary = a?.summary
  const text = summary ?? article.excerpt
  const method = summary ? a!.summary_method : 'extractive'
  return (
    <article className="rounded-xl border bg-card px-5 py-4 shadow-[0_1px_2px_rgb(16_24_40/0.04)] transition-colors hover:border-primary/30">
      <Meta article={article} />
      <h3 className="mt-1.5 text-headline [overflow-wrap:anywhere]" lang={lang}>
        <Link to={`/articles/${article.id}`} className="hover:text-primary focus-visible:underline">
          {article.title}
        </Link>
      </h3>
      {text && (
        <div className={`mt-3 border-l-2 pl-3 ${method === 'llm' ? 'border-ai/35' : 'border-border'}`}>
          <SummaryLabel method={method} modelVersion={a?.model_version} subject={article.title} />
          <p className="mt-0.5 line-clamp-2 text-sm leading-relaxed text-body [overflow-wrap:anywhere]" lang={lang}>
            {text}
          </p>
        </div>
      )}
      <div className="mt-3.5 flex items-center gap-3">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
          {a && <CategoryBadge category={a.category} />}
          {a && <SentimentBadge sentiment={a.sentiment} />}
          {!a && <Badge variant="warning">{t('Awaiting analysis')}</Badge>}
          {article.matched_keywords.slice(0, 2).map((k) => (
            <Badge key={k} variant="outline" className="text-text-secondary">
              <Tag aria-hidden="true" />
              {tData(k)}
            </Badge>
          ))}
        </div>
        {article.story && <StoryLink story={article.story} className="hidden sm:inline-flex" />}
        <OriginalLink article={article} />
      </div>
      {article.story && <StoryLink story={article.story} className="mt-2.5 sm:hidden" />}
    </article>
  )
}

/** One line in a list (overview, keyword detail): source, time, headline, tone. No summary text. */
export function ArticleRow({ article }: { article: Article }) {
  const a = article.analysis
  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex items-center justify-between gap-3">
        <Meta article={article} />
        {a && <SentimentBadge sentiment={a.sentiment} />}
      </div>
      <Link
        to={`/articles/${article.id}`}
        lang={langOf(article)}
        className="mt-1 line-clamp-2 text-sm leading-snug font-medium [overflow-wrap:anywhere] hover:text-primary focus-visible:underline"
      >
        {article.title}
      </Link>
      {article.story && <StoryLink story={article.story} className="mt-1" />}
    </li>
  )
}
