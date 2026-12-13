import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertCircle, Bot, CalendarRange, ChevronDown, ExternalLink, Info, ListOrdered, Loader2, Search, Sparkles } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { SummaryLabel } from '@/components/badges'
import { PageHeader } from '@/components/layout'
import { ColdStartNote, ErrorBlock, QueryState } from '@/components/query-state'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupTextarea } from '@/components/ui/input-group'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { api } from '@/lib/api'
import { formatDate, formatDateTime, formatRelative, modelName } from '@/lib/format'
import { t } from '@/lib/i18n'
import type { AISearchResponse, Briefing, Citation } from '@/lib/types'
import { CitedText } from '@/pages/reports'

const SUGGESTIONS = [
  'What happened with inflation this month?',
  'რა ხდება საბანკო სექტორში?',
  'Tourism news this week',
  'ახალი ინვესტიციები საქართველოში',
]

export function SearchPage() {
  const [question, setQuestion] = useState('')
  const [days, setDays] = useState('30')
  const [validation, setValidation] = useState<string | null>(null)
  const resultRef = useRef<HTMLDivElement>(null)
  const search = useMutation({
    mutationFn: (q: string) => api.aiSearch(q, Number(days)),
    onSuccess: () => requestAnimationFrame(() => resultRef.current?.focus()),
  })

  const run = (q: string) => {
    const text = q.trim()
    if (text.length < 3) {
      setValidation(t('Ask a question of at least 3 characters.'))
      return
    }
    setValidation(null)
    search.mutate(text)
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    run(question)
  }

  return (
    <>
      <PageHeader
        title={t('AI Search')}
        description={t('Ask about Georgian news in Georgian or English. Answers come only from articles we collected, and every claim links to its source.')}
      />
      <Card className="mb-6 gap-4 py-5 shadow-xs">
        <CardContent className="space-y-4 px-5">
          <form onSubmit={submit} className="space-y-2">
            <Label htmlFor="ai-q" className="text-sm font-medium">
              {t('Your question')}
            </Label>
            <InputGroup className="rounded-xl bg-background shadow-xs">
              <InputGroupTextarea
                id="ai-q"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault()
                    run(question)
                  }
                }}
                maxLength={300}
                rows={3}
                placeholder={t('e.g. What did the National Bank decide this week?')}
                aria-invalid={!!validation}
                aria-describedby="ai-q-help"
                className="min-h-20 px-4 pt-3 text-base md:text-base"
              />
              <InputGroupAddon align="block-end" className="gap-2 border-t px-2.5 py-2">
                <Select value={days} onValueChange={setDays}>
                  <SelectTrigger
                    size="sm"
                    aria-label={t('Search period')}
                    className="border-transparent bg-transparent text-muted-foreground shadow-none hover:bg-muted hover:text-foreground"
                  >
                    <CalendarRange aria-hidden="true" />
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="7">{t('Last 7 days')}</SelectItem>
                    <SelectItem value="30">{t('Last 30 days')}</SelectItem>
                    <SelectItem value="90">{t('Last 90 days')}</SelectItem>
                  </SelectContent>
                </Select>
                <InputGroupButton type="submit" variant="default" className="ml-auto h-8 rounded-lg px-3" disabled={search.isPending}>
                  {search.isPending ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Search aria-hidden="true" />}
                  {search.isPending ? t('Searching…') : t('Ask')}
                </InputGroupButton>
              </InputGroupAddon>
            </InputGroup>
            <p id="ai-q-help" className={validation ? 'text-sm text-destructive' : 'text-xs text-muted-foreground'}>
              {validation ?? t('{n}/300. Enter searches, Shift+Enter adds a line. Up to 10 questions a minute.', { n: question.length })}
            </p>
          </form>
          <div className="space-y-2 border-t pt-4">
            <p id="ai-examples" className="text-sm font-medium">
              {t('Example questions')}
            </p>
            <div className="flex flex-wrap gap-2" role="group" aria-labelledby="ai-examples">
              {SUGGESTIONS.map((s) => (
                <Button
                  key={s}
                  type="button"
                  variant="secondary"
                  size="sm"
                  className="h-auto max-w-full rounded-full px-3 py-1.5 text-left whitespace-normal"
                  onClick={() => {
                    setQuestion(s)
                    run(s)
                  }}
                >
                  {s}
                </Button>
              ))}
            </div>
          </div>
        </CardContent>
      </Card>

      <div ref={resultRef} tabIndex={-1} className="mb-8 outline-none" aria-live="polite">
        {search.isPending && (
          <div role="status" className="space-y-2 rounded-lg border bg-card p-6 text-sm text-muted-foreground">
            <p>{t('Searching collected articles…')}</p>
            <ColdStartNote />
          </div>
        )}
        {search.isError && <ErrorBlock label={t('search results')} error={search.error} onRetry={() => run(question)} />}
        {search.data && !search.isPending && <SearchResult r={search.data} />}
      </div>

      <Briefings />
    </>
  )
}

function SearchResult({ r }: { r: AISearchResponse }) {
  return (
    <section aria-label={t('Search result')} className="space-y-4">
      <Interpretation r={r} />
      {r.mode === 'generative' && r.answer && (
        <Card className="border-ai/15 bg-ai-bg/50">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-subsection">
              <Sparkles className="size-4 text-ai" aria-hidden="true" /> {t('AI-generated answer')}
            </CardTitle>
            <Badge variant="ai">{modelName(r.model)}</Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="max-w-[72ch] text-reading whitespace-pre-line text-body">
              <CitedText text={r.answer} valid={new Set(r.citations.map((c) => c.index))} hrefFor={(n) => `#cite-${n}`} />
            </p>
            <p className="flex gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />{' '}
              {t('AI-generated answer based only on the cited articles. It can contain errors; check the sources.')}
            </p>
          </CardContent>
        </Card>
      )}
      {r.mode === 'extractive' && (
        <Alert className="border-info/25 bg-info-bg text-info [&_[data-slot=alert-description]]:text-body">
          <ListOrdered aria-hidden="true" />
          <AlertTitle>{t('Search results, no generated answer')}</AlertTitle>
          <AlertDescription>
            {t('The articles that best match your question, with their summaries.')}
          </AlertDescription>
        </Alert>
      )}
      {r.mode === 'insufficient' && (
        <Alert className="border-warning/25 bg-warning-bg text-warning [&_[data-slot=alert-description]]:text-body">
          <AlertCircle aria-hidden="true" />
          <AlertTitle>{t('Not enough information')}</AlertTitle>
          <AlertDescription>
            {r.citations.length === 0
              ? t('No collected articles match this question. Try different keywords, a longer period, or the News Feed search.')
              : t('The model judged the retrieved articles insufficient to answer.')}
          </AlertDescription>
        </Alert>
      )}
      {r.citations.length > 0 && (
        <div>
          <h2 className="mb-2 text-subsection">{r.mode === 'generative' ? t('Sources cited') : t('Most relevant articles')}</h2>
          <Card className="py-1">
            <ol className="divide-y px-5">
              {r.citations.map((c) => (
                <CitationItem key={c.index} c={c} />
              ))}
            </ol>
          </Card>
        </div>
      )}
    </section>
  )
}

function Interpretation({ r }: { r: AISearchResponse }) {
  if (!r.interpreted_terms.length) return null
  return (
    <p className="text-xs text-muted-foreground">
      {r.date_from
        ? t('Searched for {terms} since {date}. Articles are found by keyword search, without AI.', {
            terms: r.interpreted_terms.map((x) => `„${x}“`).join(', '),
            date: formatDate(r.date_from),
          })
        : t('Searched for {terms}. Articles are found by keyword search, without AI.', {
            terms: r.interpreted_terms.map((x) => `„${x}“`).join(', '),
          })}
    </p>
  )
}

function CitationItem({ c }: { c: Citation }) {
  return (
    <li id={`cite-${c.index}`} className="flex scroll-mt-20 gap-4 py-4">
      <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-md border text-xs font-semibold text-text-secondary tabular-nums">
        {c.index}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-meta">
          <span className="font-medium text-text-secondary">{c.source}</span>, {formatRelative(c.published_at)}
        </p>
        <Link to={`/articles/${c.article_id}`} className="mt-0.5 block text-headline hover:text-primary [overflow-wrap:anywhere]">
          {c.title}
        </Link>
        {c.summary && (
          <div className="mt-1.5">
            {c.summary_method && <SummaryLabel method={c.summary_method} />}
            <p className="mt-0.5 line-clamp-3 text-sm leading-relaxed text-body [overflow-wrap:anywhere]">{c.summary}</p>
          </div>
        )}
        <a href={c.url} target="_blank" rel="noopener noreferrer" className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-link hover:underline">
          {t('Original')} <ExternalLink className="size-3" aria-hidden="true" />
          <span className="sr-only">
            {c.source} {t('(opens in a new tab)')}
          </span>
        </a>
      </div>
    </li>
  )
}

function Briefings() {
  const query = useQuery({ queryKey: ['briefings'], queryFn: ({ signal }) => api.briefings(signal) })
  return (
    <section aria-labelledby="briefings-heading">
      <h2 id="briefings-heading" className="text-section">
        {t('Prepared briefings')}
      </h2>
      <p className="mt-1 mb-4 max-w-[68ch] text-sm text-muted-foreground">
        {t('Answers to common questions, written once a day by AI from the articles they cite.')}
      </p>
      <QueryState
        query={query}
        label={t('briefings')}
        isEmpty={(d) => d.length === 0}
        empty={<p className="text-sm text-muted-foreground">{t('No briefings yet. New ones appear once a day.')}</p>}
      >
        {(list) => {
          const answered = (b: Briefing) => b.mode === 'generative' && !!b.answer
          const sorted = [...list].sort((a, b) => Number(answered(b)) - Number(answered(a)))
          return (
            <Card className="gap-0 overflow-hidden py-0">
              <ul className="divide-y">
                {sorted.map((b, i) => (
                  <BriefingRow key={b.question_key} b={b} answered={answered(b)} defaultOpen={i === 0 && answered(b)} />
                ))}
              </ul>
            </Card>
          )
        }}
      </QueryState>
    </section>
  )
}

function BriefingRow({ b, answered, defaultOpen }: { b: Briefing; answered: boolean; defaultOpen: boolean }) {
  const [open, setOpen] = useState(defaultOpen)
  const lang = /[Ⴀ-ჿ]/.test(b.question) ? 'ka' : 'en'
  const panelId = `brief-panel-${b.question_key}`
  const valid = new Set(b.citations.map((c) => c.index))
  return (
    <li>
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panelId}
          onClick={() => setOpen((v) => !v)}
          className="flex w-full items-center gap-3 px-5 py-4 text-left transition-colors hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none"
        >
          <span className={`min-w-0 flex-1 text-[0.96875rem] font-semibold ${answered ? 'text-foreground' : 'font-medium text-text-secondary'}`} lang={lang}>
            {b.question}
          </span>
          {answered ? (
            <Badge variant="ai" className="shrink-0">
              {t('Answered')}
            </Badge>
          ) : (
            <Badge variant="neutral" className="shrink-0">
              {t('Not covered')}
            </Badge>
          )}
          <ChevronDown className={`size-4 shrink-0 text-muted-foreground transition-transform ${open ? 'rotate-180' : ''}`} aria-hidden="true" />
        </button>
      </h3>
      {open && (
        <div id={panelId} className="px-5 pb-5">
          <p className="flex items-center gap-1.5 text-meta">
            <Bot className="size-3.5 shrink-0 text-ai" aria-hidden="true" />
            {t('Prepared briefing, generated {time} by {model}', { time: formatDateTime(b.generated_at), model: modelName(b.model_version) })}
          </p>
          {answered ? (
            <p className="mt-3 max-w-[72ch] border-l-2 border-ai/35 pl-4 text-reading whitespace-pre-line text-body" lang={lang}>
              <CitedText text={b.answer ?? ''} valid={valid} hrefFor={(n) => `#brief-${b.question_key}-${n}`} />
            </p>
          ) : (
            <p className="mt-3 text-sm text-text-secondary">{t('The collected articles from this period did not cover this question.')}</p>
          )}
          {b.citations.length > 0 && (
            <details className="group mt-4" open={answered && b.citations.length <= 3}>
              <summary className="inline-flex list-none items-center gap-1 text-sm font-medium text-link [&::-webkit-details-marker]:hidden">
                <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden="true" />
                {t('Sources ({n})', { n: b.citations.length })}
              </summary>
              <ol className="mt-2 space-y-1.5 rounded-lg bg-muted/60 p-3 text-sm">
                {b.citations.map((c) => (
                  <li key={c.index} id={`brief-${b.question_key}-${c.index}`} className="flex scroll-mt-24 gap-2">
                    <span className="shrink-0 font-medium text-text-secondary tabular-nums">[{c.index}]</span>
                    <span className="min-w-0">
                      <Link to={`/articles/${c.article_id}`} className="text-body hover:text-primary hover:underline [overflow-wrap:anywhere]">
                        {c.title}
                      </Link>
                      <span className="text-muted-foreground"> ({c.source})</span>
                    </span>
                  </li>
                ))}
              </ol>
            </details>
          )}
        </div>
      )}
    </li>
  )
}
