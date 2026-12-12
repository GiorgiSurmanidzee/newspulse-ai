"""Analyse pending / retryable articles (backlog and failed retries).

    python -m app.jobs.process [--trigger manual] [--batch-size 40]

Recovers articles stuck in 'processing' first. Article pages are re-fetched for a
short in-memory lead because lead text is never stored.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.jobs.common import base_parser, make_analyzer, make_http, make_llm, run_job
from app.services.processing import process_articles
from app.services.runs import RunRecorder


def main() -> None:
    parser = base_parser(__doc__ or "")
    parser.add_argument("--batch-size", type=int, default=None)
    args = parser.parse_args()

    async def job(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        run = await RunRecorder(sessionmaker, "process", args.trigger).start()
        llm = make_llm(settings)
        run.ai_status = "llm" if llm else "embeddings-only"
        try:
            async with make_http(settings) as http:
                await process_articles(
                    sessionmaker,
                    make_analyzer(settings, llm),
                    run,
                    batch_size=args.batch_size or settings.process_batch_size,
                    max_attempts=settings.max_processing_attempts,
                    stale_minutes=settings.stale_processing_minutes,
                    time_budget_seconds=settings.processing_time_budget_seconds,
                    http=http,
                    lead_chars=settings.lead_text_chars,
                )
        finally:
            if llm:
                await llm.aclose()
        await run.finish()
        return 0

    run_job(job)


if __name__ == "__main__":
    main()
