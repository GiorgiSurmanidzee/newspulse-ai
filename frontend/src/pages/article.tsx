import { useQuery } from '@tanstack/react-query'
import { ArrowLeft, ExternalLink, Info, Layers, Tag } from 'lucide-react'
import { useEffect } from 'react'
import { Link, useParams } from 'react-router'

import { CategoryBadge, SentimentBadge, SummaryLabel } from '@/components/badges'
import { ErrorBlock, LoadingBlock, QueryState } from '@/components/query-state'
import { coverageLine } from '@/components/story'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { api } from '@/lib/api'
import { formatDateTime, formatRelative, languageLabel, modelName } from '@/lib/format'
import { t, tData } from '@/lib/i18n'
import type { ArticleDetail } from '@/lib/types'

export function ArticlePage() {
  const { id } = useParams()
  const articleId = Number(id)
  const valid = Number.isInteger(articleId) && articleId > 0
  const query = useQuery({
    queryKey: ['article', articleId],
    queryFn: ({ signal }) => api.article(articleId, signal),
    enabled: valid,
  })
  return (
    <>
      <Link to="/news" className="mb-4 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline">
        <ArrowLeft className="size-4" aria-hidden="true" /> {t('Back to News Feed')}
      </Link>
      {!valid ? (
        <ErrorBlock label={t('article')} error={new Error(t('Invalid article link.'))} />
      ) : (
        <QueryState query={query} label={t('article')} loading={<LoadingBlock label={t('article')} />}>
          {(a) => <ArticleView a={a} />}
        </QueryState>
      )}
    </>
  )
}

function ArticleView({ a }: { a: ArticleDetail }) {
  const lang = a.language === 'ka' || a.language === 'en' ? a.language : undefined
  const an = a.analysis
  const isLlm = an?.summary_method === 'llm'
  return (
    <div className="grid gap-x-10 gap-y-8 lg:grid-cols-[minmax(0,1fr)_320px]">
      <article className="min-w-0 max-w-[75ch]">
        <header>
          <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-text-secondary">
            <span className="font-medium text-foreground">{a.source.name}</span>
            <span aria-hidden="true" className="size-1 rounded-full bg-border" />
            <time dateTime={a.published_at}>{t('{time} (Tbilisi)', { time: formatDateTime(a.published_at) })}</time>
            <span aria-hidden="true" className="size-1 rounded-full bg-border" />
            <span>{languageLabel(a.language)}</span>
          </p>
          <PageTitle title={a.title} lang={lang} />
          <a
            href={a.url}
            target="_blank"
            rel="noopener noreferrer"
            className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-primary px-3.5 py-2 text-sm font-medium text-primary-foreground hover:bg-primary-hover"
          >
            {t('Read the full article at {source}', { source: a.source.name })}
            <ExternalLink className="size-4" aria-hidden="true" />
            <span className="sr-only">{t('(opens in a new tab)')}</span>
          </a>
        </header>

        <section aria-labelledby="summary-heading" className="mt-8 border-t pt-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 id="summary-heading" className="text-subsection">
              {t('Summary')}
            </h2>
            {an?.summary && <SummaryLabel method={an.summary_method} modelVersion={an.model_version} />}
          </div>
          {an?.summary ? (
            <div className={isLlm ? 'mt-3 rounded-lg border border-ai/15 bg-ai-bg/60 px-5 py-4' : 'mt-3'}>
              <p className="text-reading text-body [overflow-wrap:anywhere]" lang={lang}>
                {an.summary}
              </p>
            </div>
          ) : (
            <p className="mt-3 text-sm text-text-secondary">
              {an
                ? t('No summary: the source does not permit showing its text and too little text was available for the AI.')
                : t('This article is waiting for AI analysis.')}
            </p>
          )}
          {a.excerpt && isLlm && (
            <div className="mt-5 border-l-2 pl-4">
              <h3 className="text-xs font-medium text-text-secondary">{t('Publisher excerpt')}</h3>
              <p className="mt-1 text-sm leading-relaxed text-body [overflow-wrap:anywhere]" lang={lang}>
                {a.excerpt}
              </p>
            </div>
          )}
          {isLlm && (
            <p className="mt-5 flex gap-2 text-meta">
              <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              {t(
                'The summary, category, tone and keywords were written by AI ({model}) from the opening of the article. AI can be wrong; the original article is the authoritative source.',
                { model: modelName(an.model_version) },
              )}
            </p>
          )}
        </section>

        {a.story && (
          <section aria-labelledby="story-heading" className="mt-8 flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card px-5 py-4">
            <div className="min-w-0">
              <h2 id="story-heading" className="flex items-center gap-2 text-subsection">
                <Layers className="size-4 text-primary" aria-hidden="true" /> {t('Part of a story')}
              </h2>
              <p className="mt-0.5 text-sm text-text-secondary">{coverageLine(a.story.article_count, a.story.source_count)}</p>
            </div>
            <Link to={`/stories/${a.story.id}`} className="text-sm font-medium text-link hover:underline">
              {t('See the timeline and how publishers covered it')}
            </Link>
          </section>
        )}

        <section aria-labelledby="related-heading" className="mt-8 border-t pt-6">
          <h2 id="related-heading" className="text-subsection">
            {t('Related coverage')}
          </h2>
          <p className="mt-1 text-meta">{t('Articles on the same subject, including from other sources.')}</p>
          {a.related.length ? (
            <ul className="mt-3 divide-y">
              {a.related.map((r) => (
                <li key={r.id} className="flex items-start justify-between gap-4 py-3">
                  <div className="min-w-0">
                    <Link to={`/articles/${r.id}`} className="text-sm font-medium leading-snug hover:text-primary [overflow-wrap:anywhere]">
                      {r.title}
                    </Link>
                    <p className="mt-0.5 text-meta">
                      {r.source.name}, {formatRelative(r.published_at)}
                    </p>
                  </div>
                  <span className="shrink-0 text-xs font-medium text-text-secondary tabular-nums">
                    {t('{pct}% similar', { pct: Math.round(r.similarity * 100) })}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-sm text-text-secondary">{t('No closely related articles found.')}</p>
          )}
        </section>
      </article>

      <aside aria-labelledby="analysis-heading" className="min-w-0">
        <Card className="gap-0 lg:sticky lg:top-20">
          <CardHeader className="pb-4">
            <CardTitle id="analysis-heading" className="text-subsection">
              {t('Analysis')}
            </CardTitle>
          </CardHeader>
          <CardContent>
            {an ? (
              <dl className="space-y-4 text-sm">
                <Row label={t('Category')}>
                  <CategoryBadge category={an.category} />
                </Row>
                <Row label={t('Sentiment')}>{an.sentiment ? <SentimentBadge sentiment={an.sentiment} /> : '—'}</Row>
                <Row label={t('Monitored keywords')}>
                  <div className="flex flex-wrap gap-1">
                    {a.matched_keywords.length
                      ? a.matched_keywords.map((k) => (
                          <Badge key={k} variant="outline" className="text-text-secondary">
                            <Tag aria-hidden="true" />
                            {tData(k)}
                          </Badge>
                        ))
                      : <span className="text-text-secondary">{t('None matched')}</span>}
                  </div>
                </Row>
                <Row label={t('AI keywords')}>
                  <div className="flex flex-wrap gap-1">
                    {an.keywords.length
                      ? an.keywords.map((k) => (
                          <Badge key={k} variant="ai" lang={lang}>
                            {k}
                          </Badge>
                        ))
                      : '—'}
                  </div>
                </Row>
                <div className="space-y-2 border-t pt-4">
                  <h3 className="text-xs font-medium text-text-secondary">{t('Processing')}</h3>
                  <Meta label={t('Model')} value={modelName(an.model_version)} />
                  <Meta label={t('Category method')} value={an.category_method === 'llm' ? 'AI' : t('Similarity to example articles')} />
                  <Meta label={t('Analysed')} value={formatRelative(an.processed_at)} />
                </div>
              </dl>
            ) : (
              <p className="text-sm text-text-secondary">{t('Not analysed yet (status: {status}).', { status: t(a.processing_status) })}</p>
            )}
          </CardContent>
        </Card>
      </aside>
    </div>
  )
}

function PageTitle({ title, lang }: { title: string; lang?: string }) {
  useEffect(() => {
    document.title = `${title} · NewsPulse AI`
  }, [title])
  return (
    <h1 className="mt-2 text-page-title [overflow-wrap:anywhere]" lang={lang}>
      {title}
    </h1>
  )
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="mb-1.5 text-xs font-medium text-text-secondary">{label}</dt>
      <dd>{children}</dd>
    </div>
  )
}

function Meta({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 text-xs">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="min-w-0 truncate text-right font-medium text-body" title={value}>
        {value}
      </dd>
    </div>
  )
}
