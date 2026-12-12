import { useMutation, useQuery } from '@tanstack/react-query'
import { AlertCircle, Bot, ExternalLink, Info, ListOrdered, Search, Sparkles } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'

import { MethodBadge } from '@/components/badges'
import { FilterSelect } from '@/components/filter-select'
import { PageHeader } from '@/components/layout'
import { ColdStartNote, ErrorBlock, QueryState } from '@/components/query-state'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { api } from '@/lib/api'
import { formatDate, formatDateTime, formatRelative, modelName, pluralize } from '@/lib/format'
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
      setValidation('Ask a question of at least 3 characters.')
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
        title="AI Search"
        description="Ask about Georgian news in Georgian or English. Answers come only from articles we collected, and every claim links to its source."
      />
      <Card className="mb-6">
        <CardContent>
          <form onSubmit={submit} className="space-y-3">
            <Label htmlFor="ai-q">Your question</Label>
            <Textarea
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
              rows={2}
              placeholder="e.g. What did the National Bank decide this week?"
              aria-invalid={!!validation}
              aria-describedby="ai-q-help"
              className="resize-none bg-card"
            />
            <p id="ai-q-help" className={validation ? 'text-sm text-destructive' : 'text-xs text-muted-foreground'}>
              {validation ?? `${question.length}/300 · Enter to search, Shift+Enter for a new line · 10 questions per minute`}
            </p>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
              <div className="flex flex-wrap gap-2" aria-label="Example questions" role="group">
                {SUGGESTIONS.map((s) => (
                  <Button
                    key={s}
                    type="button"
                    variant="outline"
                    size="sm"
                    className="h-auto max-w-full py-1 whitespace-normal"
                    onClick={() => {
                      setQuestion(s)
                      run(s)
                    }}
                  >
                    {s}
                  </Button>
                ))}
              </div>
              <div className="flex items-end gap-2">
                <div className="w-36">
                  <FilterSelect
                    id="ai-days"
                    label="Search period"
                    value={days}
                    allLabel={null}
                    onChange={setDays}
                    options={[
                      { value: '7', label: 'Last 7 days' },
                      { value: '30', label: 'Last 30 days' },
                      { value: '90', label: 'Last 90 days' },
                    ]}
                  />
                </div>
                <Button type="submit" disabled={search.isPending}>
                  <Search aria-hidden="true" />
                  {search.isPending ? 'Searching…' : 'Ask'}
                </Button>
              </div>
            </div>
          </form>
        </CardContent>
      </Card>

      <div ref={resultRef} tabIndex={-1} className="mb-8 outline-none" aria-live="polite">
        {search.isPending && (
          <div role="status" className="space-y-2 rounded-lg border bg-card p-6 text-sm text-muted-foreground">
            <p>Searching collected articles…</p>
            <ColdStartNote />
          </div>
        )}
        {search.isError && <ErrorBlock label="search results" error={search.error} onRetry={() => run(question)} />}
        {search.data && !search.isPending && <SearchResult r={search.data} />}
      </div>

      <Briefings />
    </>
  )
}

function SearchResult({ r }: { r: AISearchResponse }) {
  return (
    <section aria-label="Search result" className="space-y-4">
      <Interpretation r={r} />
      {r.mode === 'generative' && r.answer && (
        <Card className="border-primary/40 bg-accent/40">
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              <Sparkles className="size-4 text-primary" aria-hidden="true" /> AI-generated answer
            </CardTitle>
            <Badge variant="outline" className="border-primary/30 bg-card">
              {modelName(r.model)}
            </Badge>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="whitespace-pre-line">
              <CitedText text={r.answer} valid={new Set(r.citations.map((c) => c.index))} hrefFor={(n) => `#cite-${n}`} />
            </p>
            <p className="flex gap-1.5 text-xs text-muted-foreground">
              <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" /> {r.note}
            </p>
          </CardContent>
        </Card>
      )}
      {r.mode === 'extractive' && (
        <Alert>
          <ListOrdered aria-hidden="true" />
          <AlertTitle>Search results — no generated answer</AlertTitle>
          <AlertDescription>{r.note}</AlertDescription>
        </Alert>
      )}
      {r.mode === 'insufficient' && (
        <Alert>
          <AlertCircle aria-hidden="true" />
          <AlertTitle>Not enough information</AlertTitle>
          <AlertDescription>
            {r.answer ?? r.note} {r.citations.length === 0 && 'Try different keywords, a longer period, or the News Feed search.'}
          </AlertDescription>
        </Alert>
      )}
      {r.citations.length > 0 && (
        <div>
          <h2 className="mb-3 text-sm font-semibold">{r.mode === 'generative' ? 'Sources cited' : 'Most relevant articles'}</h2>
          <ol className="space-y-3">
            {r.citations.map((c) => (
              <CitationItem key={c.index} c={c} />
            ))}
          </ol>
        </div>
      )}
    </section>
  )
}

function Interpretation({ r }: { r: AISearchResponse }) {
  if (!r.interpreted_terms.length) return null
  return (
    <p className="text-xs text-muted-foreground">
      Searched for: {r.interpreted_terms.map((t) => `“${t}”`).join(', ')}
      {r.date_from ? ` · since ${formatDate(r.date_from)}` : ''} (keyword search, no AI involved in finding articles)
    </p>
  )
}

function CitationItem({ c }: { c: Citation }) {
  return (
    <li id={`cite-${c.index}`} className="flex scroll-mt-20 gap-3 rounded-lg border bg-card p-3">
      <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-muted text-xs font-semibold">{c.index}</span>
      <div className="min-w-0">
        <Link to={`/articles/${c.article_id}`} className="font-medium hover:text-primary hover:underline [overflow-wrap:anywhere]">
          {c.title}
        </Link>
        {c.summary && <p className="mt-1 text-sm text-foreground/80 [overflow-wrap:anywhere]">{c.summary}</p>}
        <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span>
            {c.source} · {formatRelative(c.published_at)}
          </span>
          {c.summary && c.summary_method && <MethodBadge method={c.summary_method} />}
          <a href={c.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
            Original <ExternalLink className="size-3" aria-hidden="true" />
            <span className="sr-only">(opens in a new tab)</span>
          </a>
        </div>
      </div>
    </li>
  )
}

function Briefings() {
  const query = useQuery({ queryKey: ['briefings'], queryFn: ({ signal }) => api.briefings(signal) })
  return (
    <section aria-labelledby="briefings-heading">
      <h2 id="briefings-heading" className="mb-1 text-lg font-semibold">
        Prepared briefings
      </h2>
      <p className="mb-4 max-w-3xl text-sm text-muted-foreground">
        Pre-generated once a day by an open LLM on our automation servers, using only the articles they cite. They are not live answers; the
        date and model are shown on each.
      </p>
      <QueryState
        query={query}
        label="briefings"
        isEmpty={(d) => d.length === 0}
        empty={<p className="text-sm text-muted-foreground">No briefings have been generated yet. They are created by the daily report job.</p>}
      >
        {(list) => (
          <div className="grid gap-4 lg:grid-cols-2">
            {list.map((b) => (
              <BriefingCard key={b.question_key} b={b} />
            ))}
          </div>
        )}
      </QueryState>
    </section>
  )
}

function BriefingCard({ b }: { b: Briefing }) {
  const [open, setOpen] = useState(false)
  const lang = /[Ⴀ-ჿ]/.test(b.question) ? 'ka' : 'en'
  return (
    <Card>
      <CardHeader>
        <CardTitle className="text-base" lang={lang}>
          {b.question}
        </CardTitle>
        <CardDescription>
          <Bot className="mr-1 inline size-3.5 align-[-2px]" aria-hidden="true" />
          Prepared briefing — generated {formatDateTime(b.generated_at)} by {modelName(b.model_version)}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {b.mode === 'generative' && b.answer ? (
          <p className="whitespace-pre-line" lang={lang}>
            <CitedText text={b.answer} valid={new Set()} />
          </p>
        ) : (
          <p className="text-muted-foreground">{b.answer ?? 'The collected articles from this period did not cover this question.'}</p>
        )}
        {b.citations.length > 0 && (
          <>
            <Button variant="link" size="sm" className="h-auto p-0" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
              {open ? 'Hide' : 'Show'} {pluralize(b.citations.length, 'source')}
            </Button>
            {open && (
              <ol className="space-y-1.5">
                {b.citations.map((c) => (
                  <li key={c.index} id={`brief-${b.question_key}-${c.index}`} className="flex gap-2">
                    <span className="text-muted-foreground tabular-nums">[{c.index}]</span>
                    <Link to={`/articles/${c.article_id}`} className="hover:text-primary hover:underline">
                      {c.title}
                    </Link>
                  </li>
                ))}
              </ol>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
