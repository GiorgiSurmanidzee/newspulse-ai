import { ExternalLink } from 'lucide-react'
import { Link } from 'react-router'

import { CategoryBadge, MethodBadge, SentimentBadge } from '@/components/badges'
import { Badge } from '@/components/ui/badge'
import { formatDateTime, formatRelative, languageLabel } from '@/lib/format'
import type { Article } from '@/lib/types'

export function ArticleCard({ article, compact = false }: { article: Article; compact?: boolean }) {
  const a = article.analysis
  const lang = article.language === 'ka' ? 'ka' : article.language === 'en' ? 'en' : undefined
  return (
    <article className="rounded-lg border bg-card p-4 shadow-xs">
      <div className="mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <span className="font-medium text-foreground/80">{article.source.name}</span>
        <span aria-hidden="true">·</span>
        <time dateTime={article.published_at} title={formatDateTime(article.published_at)}>
          {formatRelative(article.published_at)}
        </time>
        <span aria-hidden="true">·</span>
        <span>{languageLabel(article.language)}</span>
      </div>
      <h3 className="text-base leading-snug font-semibold [overflow-wrap:anywhere]" lang={lang}>
        <Link to={`/articles/${article.id}`} className="hover:text-primary hover:underline focus-visible:underline">
          {article.title}
        </Link>
      </h3>
      {!compact && a?.summary && (
        <p className="mt-2 text-sm text-foreground/85 [overflow-wrap:anywhere]" lang={lang}>
          {a.summary}
        </p>
      )}
      {!compact && !a?.summary && article.excerpt && (
        <p className="mt-2 text-sm text-foreground/85 [overflow-wrap:anywhere]" lang={lang}>
          {article.excerpt}
        </p>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-1.5">
        {a && <CategoryBadge category={a.category} />}
        {a && <SentimentBadge sentiment={a.sentiment} />}
        {a?.summary && <MethodBadge method={a.summary_method} modelVersion={a.model_version} />}
        {!a && <Badge variant="outline">Awaiting analysis</Badge>}
        {article.matched_keywords.slice(0, 3).map((k) => (
          <Badge key={k} variant="outline" className="border-primary/20 text-primary">
            {k}
          </Badge>
        ))}
        <a
          href={article.url}
          target="_blank"
          rel="noopener noreferrer"
          className="ml-auto inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
        >
          Read at {article.source.name}
          <ExternalLink className="size-3" aria-hidden="true" />
          <span className="sr-only">(opens in a new tab)</span>
        </a>
      </div>
    </article>
  )
}
