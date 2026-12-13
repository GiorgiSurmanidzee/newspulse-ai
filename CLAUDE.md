# NewsPulse AI: instructions for Claude

An AI media-monitoring platform for Georgian news. The jobs collect public news
every two hours, analyse it with open models run locally on CI runners, and serve
analytics, reports and grounded search through a read-only API and a React SPA.
Running cost: $0.

## Layout

```
backend/   FastAPI API, SQLAlchemy models, Alembic migrations, collectors, AI pipeline, jobs
  app/api/v1/        HTTP routes (read-only, plus token-gated admin)
  app/collectors/    HttpClient (robots, throttle, retries) + one collector per source
  app/ai/            providers (OpenAI-compatible), embeddings, classifier, versioned prompts
  app/services/      collection, processing, keywords, reports, ai_search, query_parser,
                     stories (rule-based grouping), story_analysis (cited LLM analysis)
  app/repositories/  read queries for the API
  app/jobs/          CLI entry points run by GitHub Actions (pipeline, process, report, collect, stories)
  eval/              AI evaluation set (URLs + labels only) and runner; eval/stories: grouping eval
frontend/  Vite + React 19 + TS + Tailwind v4 + shadcn/ui; TanStack Query; Recharts
.github/   CI, deploy (the only place migrations run), scheduled jobs
docs/      architecture, sources, AI evaluation, deployment
```

## Commands

```bash
# backend (Python 3.12 via uv)
cd backend
uv sync                                   # add --extra ai for fastembed/numpy (jobs, eval)
uv run ruff check . && uv run ruff format --check .
uv run pytest -q                          # needs local Postgres + pgvector (TEST_DATABASE_URL)
uv run alembic upgrade head               # local only; production migrates via deploy.yml
uv run uvicorn app.main:app --reload
uv run --extra ai python -m app.jobs.pipeline --max-items 5   # LLM_BASE_URL optional

# frontend
cd frontend
pnpm dev | pnpm typecheck | pnpm lint | pnpm test | pnpm build
BASE_URL=http://localhost:5173 pnpm e2e
```

## Non-negotiable rules

- **Secrets**: only in environment variables or platform secrets, read through
  `Settings` (`SecretStr`). Never commit `.env`; `.env.example` holds placeholders only.
- **Copyright**: never store or show full article text. The lead text lives only in
  memory during the pipeline run. Show a publisher excerpt only when
  `Source.display_excerpt` is true. Always link to the original.
- **Collection**: never get around logins, paywalls, bot challenges or region
  limits. Use `HttpClient` only (it enforces robots.txt, the host allowlist,
  throttling and size limits).
- **Honest labels**: rule-based output (keyword matching, statistics, story
  selection, extractive search) is never presented as AI. Generative text shows the
  model name. Extractive search results are never styled as an answer.
- **No fake data**: never fabricate statistics, evaluation results or articles. The
  evaluation records what the model actually produced.
- **Zero cost**: no paid APIs, plans or services without explicit approval from the owner.
- **Migrations**: only `deploy.yml` runs them (advisory lock, direct connection). The
  API and jobs never migrate; jobs exit with code 3 on a schema mismatch. Migrations
  are expand/contract (backward compatible with the deployed API).
- **DB roles**: the API uses `newspulse_ro` (SELECT only). Jobs use `newspulse_rw`.

## Conventions

- Python: type hints everywhere, async I/O, Pydantic models at the edges,
  `structlog` with key=value events, ruff (line length 100). Parsers are pure
  functions tested with synthetic fixtures in `tests/fixtures/`.
- Prompts are versioned YAML (`app/ai/prompts/*_vN.yaml`). Change behaviour by adding
  a new version, evaluate it with `eval/run_eval.py`, then switch the default.
  Untrusted text goes inside delimiters and passes through `neutralize()`.
- LLM output is validated with Pydantic; there is one targeted repair retry, then the
  article is marked `failed` (retried next run, max 3 attempts).
- Frontend: reuse `components/ui` (shadcn) and the tokens in `index.css`. Every data
  view goes through `QueryState` (loading / empty / error). Filters live in the URL.
  Charts follow the dataviz rules: fixed categorical order, a table view, no dual
  axes, sentiment with labels.

## Code review criteria

When reviewing a change, check in this order:

1. **Correctness**: the failure scenario, edge cases, async misuse (missing `await`,
   lazy loads in async SQLAlchemy), timezone handling (store UTC, display Tbilisi).
2. **Security**:
   - validation on every input;
   - bound SQL parameters only, and `tsquery` built only by `query_parser`;
   - no user-supplied URL is ever fetched (SSRF);
   - CORS stays restricted;
   - admin routes are token-gated;
   - error envelopes are safe (no stack traces or SQL);
   - a prompt-injection guard covers any new prompt input.
3. **Compliance and honesty**: the rules above (copyright, labels, no fake data).
4. **Scraping**: any change under `backend/app/collectors/` or
   `backend/app/services/collection.py` must pass the checklist in
   [`.claude/skills/web-scraping-best-practices/SKILL.md`](.claude/skills/web-scraping-best-practices/SKILL.md)
   §10. Look for:
   - HttpClient bypassed;
   - unbounded retries;
   - I/O inside parsers;
   - naive datetimes;
   - fetching before dedup;
   - stored full text;
   - missing compliance notes or tests;
   - new paid or browser-automation dependencies.
5. **Tests**: new behaviour has a test. Bug fixes include a regression test.
6. **Frontend**:
   - states handled (loading, empty, error, long content);
   - keyboard and screen-reader access;
   - works at 375 px;
   - axe clean (e2e).
