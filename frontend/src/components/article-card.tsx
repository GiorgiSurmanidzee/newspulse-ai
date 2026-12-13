import { ExternalLink } from 'lucide-react'
import { Link } from 'react-router'

import { CategoryBadge, MethodBadge, SentimentBadge } from '@/components/badges'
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
      className="inline-flex shrink-0 items-center gap-1 text-xs font-medium text-muted-foreground hover:text-primary hover:underline"
    >
      {t('Original')}
      <ExternalLink className="size-3" aria-hidden="true" />
      <span className="sr-only">
        {t('Read at {source}', { source: article.source.name })} {t('(opens in a new tab)')}
      </span>
    </a>
  )
}

/** Feed card: headline, a two-line summary (full text on the article page), and a few tags. */
export function ArticleCard({ article }: { article: Article }) {
  const a = article.analysis
  const lang = langOf(article)
  const text = a?.summary ?? article.excerpt
  return (
    <article className="rounded-xl border bg-card px-5 py-4 shadow-xs transition-colors hover:border-primary/30">
      <Meta article={article} />
      <h3 className="mt-1.5 text-base leading-snug font-semibold [overflow-wrap:anywhere]" lang={lang}>
        <Link to={`/articles/${article.id}`} className="hover:text-primary focus-visible:underline">
          {article.title}
        </Link>
      </h3>
      {text && (
        <p className="mt-1.5 line-clamp-2 text-sm leading-relaxed text-muted-foreground [overflow-wrap:anywhere]" lang={lang}>
          {text}
        </p>
      )}
      <div className="mt-3 flex items-center gap-3">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5">
          {a && <CategoryBadge category={a.category} />}
          {a && <SentimentBadge sentiment={a.sentiment} />}
          {a?.summary && <MethodBadge method={a.summary_method} modelVersion={a.model_version} />}
          {!a && <Badge variant="outline">{t('Awaiting analysis')}</Badge>}
          {article.matched_keywords.slice(0, 2).map((k) => (
            <Badge key={k} variant="outline" className="border-primary/20 text-primary">
              {tData(k)}
            </Badge>
          ))}
        </div>
        <OriginalLink article={article} />
      </div>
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
    </li>
  )
}
