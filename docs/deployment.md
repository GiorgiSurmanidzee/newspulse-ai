# Deployment (all free tiers)

| Piece | Where | Plan |
|---|---|---|
| PostgreSQL + pgvector | Neon | Free (1 GB storage and 100 CU-hours per project per month, scales to zero; hard limits, no overage billing) |
| API (FastAPI, Docker) | Render web service | Free (512 MB, sleeps after 15 min idle) |
| Web UI (static) | Render static site | Free |
| Jobs: collection, AI, reports | GitHub Actions | Free for public repositories |

No paid plan, add-on or API is used anywhere.

## Secrets: where each one lives

| Name | Stored in | Database role |
|---|---|---|
| `DATABASE_URL` | Render → newspulse-api → Environment | `newspulse_ro` (SELECT only), pooled endpoint |
| `CORS_ORIGINS` | Render → newspulse-api | (the static site URL) |
| `VITE_API_URL` | Render → newspulse-web | (the API URL; public, not a secret) |
| `DATABASE_URL_RW` | GitHub → Settings → Secrets → Actions | `newspulse_rw`, used by the scheduled jobs |
| `MIGRATION_DATABASE_URL` | GitHub Actions secret, environment `production` | owner role, **direct** (non-pooler) endpoint |
| `RENDER_DEPLOY_HOOK_URL` | GitHub Actions secret, environment `production` | — (API service) |
| `RENDER_WEB_DEPLOY_HOOK_URL` | GitHub Actions secret, environment `production` | — (static site) |

The admin routes stay disabled in production: no `ADMIN_TOKEN` or `DATABASE_URL_RW`
is set on Render. Use "Run workflow" on the *Pipeline* action for manual runs.

## First-time setup

1. **Neon:** create a project in the region closest to Frankfurt. In the SQL
   editor, run `CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;`.
   (The migration does this too, if the owner role is allowed to.)
2. **Migrate once**, with the owner role over the direct connection:
   `MIGRATION_DATABASE_URL=… uv run alembic upgrade head`. This creates the tables
   and the `newspulse_ro` / `newspulse_rw` roles, without passwords.
3. **Set the role passwords out-of-band.** In the SQL editor, run
   `ALTER ROLE newspulse_ro PASSWORD '…'; ALTER ROLE newspulse_rw PASSWORD '…';`.
   Use generated passwords and never commit them. Build the two connection strings
   from these.
4. **GitHub:** add the Actions secrets listed above, and create an environment
   named `production`.
5. **Render:** New → Blueprint → select the repo (it reads `render.yaml`). Enter
   `DATABASE_URL`, `CORS_ORIGINS` and `VITE_API_URL`. Copy the API's deploy hook
   URL into the `RENDER_DEPLOY_HOOK_URL` secret.
6. **Run** *Pipeline* (workflow_dispatch). Then *Daily report*, with backfill 1.

## How a code change ships

push to `main` → **CI** (lint, tests, builds, audits, secret scan) → **Deploy**
(`alembic upgrade head` under the `db-migrations` concurrency group and
`pg_advisory_lock`, then the Render deploy hooks for the API and the static site).

**Current state:** deploys are manual and the *Deploy* workflow is disabled (no deploy
hooks are stored). A manual deploy keeps the same order: `alembic upgrade head` with the
owner's direct connection, then the push to `main` (so the scheduled jobs never run code
against an older schema), then the Render deploys of the API and the static site. The scheduled *Pipeline* and *Daily report*
workflows keep running: they change data, not code. To ship code again, add the
`RENDER_DEPLOY_HOOK_URL` and `RENDER_WEB_DEPLOY_HOOK_URL` secrets (Render → service →
Settings → Deploy Hook), then enable *Deploy* in the Actions tab.

## Free-tier budget

- **Neon compute:** at 0.25 CU, the pipeline runs every 2 hours, and each run keeps
  compute awake for about 25 minutes (the run plus the 5-minute suspend delay):
  ≈ 0.25 × 0.42 h × 360 ≈ **38 CU-h/month**. The daily report adds about
  0.25 × 0.15 h × 30 ≈ 1 CU-h. The rest of the 100 CU-h covers visitors (each burst
  of visits wakes compute for at least 5 minutes).
  - If the limit is ever reached, Neon **suspends** compute until the next month.
    It does not bill: there is no card on file and the limits are hard.
  - Check usage in Neon → Project → Usage.
- **Neon storage:** about 5 KB per article, including the embedding. Pruning starts
  at 800 MB of the 1 GB.
- **Render:** a single free web service (750 instance-hours a month covers it), plus
  a static site.
- **GitHub Actions:** standard runners are free for public repositories. Each run
  uses about 25 minutes of a 4-vCPU runner, and the model cache needs about 3 GB of
  the 10 GB cache.

## Operational notes

- **Scheduled workflows on public repositories are paused after 60 days without
  commits.** Re-enable them in the Actions tab (or push a commit).
- **Scheduled runs can start late** during busy periods. The pipeline catches up
  on the next run, because it reads each source's current listing (25 newest items
  per source per run).
- **Cold starts:** the API sleeps after 15 minutes idle; the first request takes up
  to about a minute. The UI says so after 4 seconds.
- **Model cache:** `~/.cache/newspulse` (llama-server, GGUF ~2.7 GB, ONNX) is
  cached by `actions/cache`. The key changes when the pinned model or binary
  changes. Everything is SHA-256 verified on download.
- **Storage guard:** the daily job prunes embeddings and excerpts of articles older
  than 180 days if the database exceeds 800 MB.
