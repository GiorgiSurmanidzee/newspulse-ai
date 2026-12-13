# Architecture

NewsPulse AI is a **modular monolith**: one Python codebase with clear modules,
deployed as three pieces that each fit a free tier.

```
                    ┌──────────────────────────── GitHub Actions (free, public repo) ─────────────────────────────┐
                    │  pipeline.yml  2-hourly python -m app.jobs.pipeline                                          │
                    │     collect: HttpClient (robots.txt, 1 req/s/host, retries) → parse → dedupe → INSERT         │
 public news sites ─┼──►  analyse: lead text (memory only) → llama-server (Qwen3.5-4B, local) + fastembed (MiniLM)    │
                    │              → summary, keywords, category, sentiment, embedding → keyword rules              │
                    │     stories: e5 embeddings → rule-based grouping → multi-source LLM analysis (cited)          │
                    │  report.yml   daily    daily report + prepared briefings (grounded RAG) + storage pruning     │
                    │  deploy.yml   on main  alembic upgrade (advisory lock) → Render deploy hook                   │
                    └──────────────────────────────────────────┬──────────────────────────────────────────────────┘
                                                               │ newspulse_rw
                                                               ▼
                                              Neon Postgres (free): pgvector, pg_trgm, FTS
                                                               ▲ newspulse_ro (SELECT only)
                                                               │
   Browser ── React SPA (Render static site) ──── HTTPS ──── FastAPI (Render free web service, 512 MB)
```

## Why this shape

| Decision | Reason |
|---|---|
| AI runs in GitHub Actions, not in the API | Render Free has 512 MB and 0.1 CPU. A 4B model needs ~3 GB RAM and real CPU. Public-repo runners have 4 vCPU and 16 GB for free. |
| Collect and analyse in **one process** | Lead text can be passed to the model in memory, so no article text is ever stored. |
| Read-only database role for the API | A bug or injection in the public API cannot modify data. |
| Migrations only in `deploy.yml` | Exactly one migrator, with a `concurrency` group plus `pg_advisory_lock`, over a direct (non-pooled) connection. Render deploys only after the migration succeeds. |
| Search = Postgres FTS + trigram, no embedder in the API | The ONNX embedder does not fit the API's memory. The `simple` FTS config with prefix matching and a light Georgian/English stemmer works for both languages. Related articles use stored pgvector embeddings. |
| Deterministic workflows, not agents | Every step is a fixed function with a validated output, so it is testable, cheap and predictable. |

## Article processing states

```
pending ──claim (FOR UPDATE SKIP LOCKED, attempts+1)──► processing ──► completed
   ▲                                                          │
   └──── stale > 30 min (crash) and attempts < 3 ◄────────────┤
                                                              └──► failed (retried next run while attempts < 3)
```

- Claims happen in chunks of 4. Once the 15-minute time budget is spent, the job
  stops claiming new articles; the rest stay `pending` for the next run
  without using up an attempt.
- `recover_stale` runs at the start of every processing job.

## AI pipeline per article

1. **Input routing:** use the lead text if it has at least 200 characters; otherwise
   the publisher excerpt; otherwise only the title. The choice is recorded as
   `input_scope`.
2. **Embedding:** MiniLM (multilingual, 384-dim, ONNX via fastembed). Used for
   related articles, and as the category fallback without an LLM.
3. **LLM call:** prompt `article_analysis_v3`, with a JSON-schema constrained
   response from llama-server. It returns the summary (in the article's language),
   3–6 keywords, a category and the sentiment.
4. **Validation:** Pydantic checks the output, including URL stripping and a
   truncation guard. One targeted repair retry, otherwise `failed`.
5. **Keyword monitoring (rule-based, not AI):**
   - Georgian stems and aliases are matched in the title, excerpt and summary;
   - acronyms are matched case-sensitively;
   - relevance = min(1, (3·title + body) / 6).

`model_version` = `llm | embedder | prompt version`, stored with every analysis.

## Story Intelligence

Runs at the end of every pipeline run (and as `python -m app.jobs.stories` for backfills):

1. **Group (rule-based, embeddings only).** Up to 3 × 200 unassigned articles, oldest
   first, are embedded with multilingual-e5-small (headline + publisher excerpt, stored
   in `article_cluster_vectors`), centred per language, and assigned online to the best
   open story or a new one (`app/services/stories.py`). Each assignment stores its
   cosine, anchor cosine and score in `story_articles`. Thresholds come from the
   evaluation in [ai-evaluation.md](ai-evaluation.md#story-intelligence-grouping-articles-into-stories).
2. **Analyse (LLM).** Stories with 2+ publishers whose membership changed get a
   multi-source analysis in Georgian and English, numbered sources only, with
   citation and grounding checks (`app/services/story_analysis.py`). Stored per member
   fingerprint in `story_analyses`, so an unchanged story is never regenerated.

Status (developing ≤ 12 h, stable ≤ 72 h, ended) and the trending score
(`articles_24h · (1 + 0.5 · (publishers_24h − 1))`) are computed at read time. The API
lists only stories with 2+ articles; singletons stay internal so later articles can join.

## AI Search modes

| Mode | When | What the UI shows |
|---|---|---|
| `generative` | An LLM is configured (`LLM_BASE_URL`) and every `[n]` citation matches a retrieved article | "AI-generated answer" card with the model name, plus cited sources |
| `extractive` | Production default (no LLM on Render) | "Search results — no generated answer" banner and ranked articles. Never styled as an answer. |
| `insufficient` | No relevant articles, or the model says the sources do not cover the question | "Not enough information" |

**Prepared briefings** bring real generative output to production at zero cost:
the daily job answers 4 fixed questions with the local LLM, validates the
citations, and stores the result with its model name and date.

## Security controls

- **Input:** Pydantic validation on every parameter (lengths, ranges, enums).
- **SQL:** bound parameters only. The tsquery is built from sanitised word
  characters only.
- **SSRF:** collectors fetch only allowlisted hosts (re-checked after redirects);
  no endpoint fetches a user URL.
- **Browser and HTTP:**
  - CORS limited to the site origin;
  - security headers plus CSP;
  - slowapi rate limits (120/min overall, 10/min for AI search, 2/hour for admin).
- **Prompt injection:**
  - untrusted text is wrapped in `<article>` / `<sources>` delimiters, and
    `neutralize()` stops it from closing them;
  - system rules treat that text as data;
  - outputs are schema-validated, URLs are stripped, and citations are checked.
- **Errors:** the error envelope never includes stack traces.
- **Admin:** routes are off unless a token and a read-write URL are configured; the
  token is compared in constant time.
- **Secrets:** only in Render and GitHub secrets. CI runs gitleaks; GitHub push
  protection is enabled.
