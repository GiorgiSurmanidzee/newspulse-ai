# NewsPulse AI

AI media monitoring for Georgian news. NewsPulse AI collects public news from five
Georgian sources every two hours. It analyses each article with open models that run
on the CI runner, and serves analytics, daily reports, keyword monitoring and
source-grounded search through a read-only API and a React dashboard.

**Running cost: $0.** No paid API, plan or service is used.

| | |
|---|---|
| Live app | _added after deployment_ |
| API docs | _added after deployment_ (`/docs`, `/redoc`) |

## What it does

| Page | What you get | How it is produced |
|---|---|---|
| Overview | Volume, top sources, sentiment, categories, trending keywords, latest run | SQL aggregates over stored analyses |
| News Feed | Filterable, searchable feed (Georgian and English) with filters in the URL | Postgres full-text + trigram search; AI summary per article |
| Story Intelligence | Articles about the same event from different publishers and languages, grouped into stories with a timeline, a per-publisher comparison and a cited analysis | Rule-based grouping on e5 embeddings (evaluated: test P 0.75 / R 0.72, cross-publisher P 0.98); LLM analysis with citation and grounding checks (model name shown) |
| Keyword Monitoring | Shared keywords with 7/30-day trends, plus a personal watchlist kept in your browser | Rule-based matching (labelled as such) |
| Analytics | Volume by source, category and sentiment over 7–90 days, each chart with a table view | SQL aggregates |
| AI Reports | One daily brief with numbered citations | Rule-based story selection + LLM overview (model name shown) |
| AI Search | Ask a question and get ranked sources, or a prepared briefing | Retrieval; extractive in production, generative briefings made by the daily job |
| Sources | Collection health, robots.txt and terms checks, excerpt policy per source | Run records |
| Automation Logs | Every job run with counts, errors and duration | `collection_runs` table |

## Sources

bm.ge, InterPressNews (Georgian and English), Geostat (English) and Forbes Georgia.
Each was checked for robots.txt **and** terms of use. Excerpts are shown only where the
terms allow it, and every item links to the original. netgazeti.ge (bot challenge) and
civil.ge (robots.txt disallows everything) are excluded. Details are in
[docs/sources.md](docs/sources.md).

## Architecture

```
GitHub Actions cron (every 2 h)
  python -m app.jobs.pipeline
    collect (httpx, robots.txt, 1 req/s per host) → dedupe → Postgres
    analyse: llama.cpp llama-server + Qwen3.5-4B (GGUF, CPU) + MiniLM embeddings
  python -m app.jobs.report (daily): report, prepared briefings, pruning
        │
        ▼
Neon Postgres (pgvector) ◄── FastAPI on Render Free (read-only DB role)
                                   ▲
                    React SPA on Render static site
```

- **No article bodies are stored.** The lead text exists only in memory during the
  run. What is stored is metadata, a ≤300-character publisher excerpt, and our own
  summary, category, sentiment, keywords and embedding.
- **The models run on the CI runner, not in the API.** Render Free has 512 MB, so the
  API serves stored results and runs retrieval only.
- **Workflows are deterministic, not agents.** Every LLM output is validated against a
  Pydantic schema, gets one targeted repair retry, and is otherwise marked `failed` and
  retried in the next run (at most 3 attempts).
- **Migrations run only in `deploy.yml`**, under an advisory lock and before the API
  deploys. They are backward compatible (expand/contract).

More in [docs/architecture.md](docs/architecture.md).

## AI, labelled honestly

- **Generated text always shows the model name.** This covers summaries, report
  overviews and briefings.
- **Rule-based output is never called AI.** This covers keyword matches, statistics,
  story selection and story grouping.
- **Production search is extractive.** It returns ranked articles with their stored
  summaries, under a "No generated answer" banner, and is never styled as an answer.
- **Prepared briefings are generative.** The daily job produces them with retrieval
  over the last 7 days, and they show their generation date and model.
- **Citations are validated.** An answer that cites nothing, or a source that was not
  retrieved, is discarded.
- **Prompts are versioned** (`app/ai/prompts/*_vN.yaml`).
- **Untrusted text is delimited and neutralised** against prompt injection.

### Evaluation

The evaluation set has 46 real articles (29 Georgian, 17 English). It stores URLs and
labels only; the article text is fetched at run time. The runner records what the
model actually produced. Production configuration (Qwen3.5-4B, prompt v3):

| Valid output after retry | Category (lenient) | Sentiment | Keyword hit | Summary in article language | p50 latency |
|---|---|---|---|---|---|
| 97.8% | 86.7% | 86.7% | 87.8% | 100% | 17.6 s (laptop CPU) |

The labels were drafted by the AI assistant and then reviewed. With 46 items, one
item is about 2 points. Full results and methodology are in
[docs/ai-evaluation.md](docs/ai-evaluation.md).

## Stack

- **Backend:** Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic,
  PostgreSQL + pgvector, httpx, BeautifulSoup, feedparser, structlog, slowapi, pytest,
  ruff, uv.
- **AI:** llama.cpp `llama-server` (OpenAI-compatible, JSON-schema output),
  Qwen3.5-4B Q4_K_M, fastembed (ONNX) MiniLM.
- **Frontend:** React 19, TypeScript, Vite, Tailwind v4, shadcn/ui, TanStack Query,
  React Router, Recharts, Vitest, Playwright + axe.
- **Infrastructure:** Docker, GitHub Actions, Render, Neon.

## Security

- **Secrets** come only from environment variables or platform secrets, as `SecretStr`.
  CI runs gitleaks.
- **The public API uses a SELECT-only database role.** Jobs use a separate read-write
  role.
- **Input and queries:**
  - Every input is validated.
  - SQL uses bound parameters only.
  - The `tsquery` is built by a parser, never from raw input.
  - Errors return a safe envelope with no stack traces or SQL.
- **Rate limiting:** AI search is limited to 10 per minute. The client key cannot be
  spoofed with `X-Forwarded-For`.
- **CORS** is restricted to the frontend origin.
- **Admin routes** need a token, compared in constant time, and are off when no token
  is set.
- **SSRF:** no user-supplied URL is ever fetched. The collector checks its host
  allowlist on every redirect hop and caps response size while streaming.

## Run locally

Requires Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and
Postgres 16 with pgvector (or `docker compose up`).

```bash
cp .env.example .env                        # fill in local values
cd backend && uv sync --extra ai
uv run alembic upgrade head
uv run python -m app.jobs.pipeline --max-items 5 --skip-ai   # or start llama-server and set LLM_BASE_URL
uv run uvicorn app.main:app --reload

cd ../frontend && pnpm install && VITE_API_URL=http://localhost:8000 pnpm dev
```

## Tests

```bash
cd backend && uv run ruff check . && uv run pytest -q
cd frontend && pnpm lint && pnpm typecheck && pnpm test && pnpm build
BASE_URL=http://localhost:5173 pnpm e2e
```

Backend: unit and integration tests against real Postgres. They cover parsers on
synthetic fixtures, HttpClient safety, the processing state machine, the API, reports
and the query parser. Frontend: component tests, plus Playwright smoke tests with axe
(WCAG 2.2 AA) at desktop and 375-px mobile widths.

## Operations

- Scheduled workflows: `pipeline.yml` every 2 hours, `report.yml` daily at 00:40
  Tbilisi time. Both can also be started by hand.
- GitHub turns off scheduled workflows in a public repository after 60 days without a
  commit. To turn them back on, go to **Actions**, open the workflow and choose
  **Enable workflow**.
- Free-tier budget, secrets and first-time setup are in
  [docs/deployment.md](docs/deployment.md).

## Limitations

- **Small-model errors:** a 4B model makes mistakes in Georgian, such as misspelled
  names and occasional wrong numbers. Every summary is labelled and links to the
  original.
- **Search stemming:** Postgres has no Georgian stemmer, so search uses the `simple`
  configuration plus a light suffix stemmer.
- **Cold starts:** Render Free sleeps when idle, so the first request takes about a
  minute.
- **Schedule delays:** GitHub can delay scheduled runs.
- **Markup changes:** collectors depend on the publishers' page markup. Parsers are
  tested against fixtures, and failures show up in Automation Logs.

## Docs

[Architecture](docs/architecture.md) · [Sources and compliance](docs/sources.md) ·
[AI evaluation](docs/ai-evaluation.md) · [Deployment](docs/deployment.md)
