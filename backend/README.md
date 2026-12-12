# NewsPulse AI backend

FastAPI API, collectors, AI pipeline and scheduled jobs. See the
[root README](../README.md) and [docs/architecture.md](../docs/architecture.md).

```bash
uv sync                      # API only; add --extra ai for jobs and the evaluation
uv run pytest -q             # needs Postgres + pgvector (TEST_DATABASE_URL)
uv run uvicorn app.main:app --reload
uv run --extra ai python -m app.jobs.pipeline --max-items 5
```
