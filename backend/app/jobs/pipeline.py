"""Hourly pipeline: collect new articles, then analyse them in the same process.

    python -m app.jobs.pipeline [--trigger schedule] [--skip-ai]

Collect and analyse share one process so the article lead text can be passed to
the AI step in memory and never stored.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collectors.registry import SOURCES
from app.core.config import Settings
from app.jobs.common import base_parser, make_analyzer, make_http, make_llm, run_job
from app.jobs.stories import run_story_steps
from app.models import RunStatus
from app.services.collection import collect_all
from app.services.processing import process_articles
from app.services.runs import RunRecorder
from app.services.seed import seed_reference_data


def main() -> None:
    parser = base_parser(__doc__ or "")
    parser.add_argument("--skip-ai", action="store_true", help="Collect only.")
    parser.add_argument("--max-items", type=int, default=None)
    args = parser.parse_args()

    async def job(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        async with sessionmaker() as session:
            await seed_reference_data(session)
        run = await RunRecorder(sessionmaker, "pipeline", args.trigger).start()
        llm = None
        try:
            async with make_http(settings) as http:
                leads = await collect_all(
                    sessionmaker,
                    http,
                    SOURCES,
                    run,
                    max_items=args.max_items or settings.max_items_per_source,
                    lead_chars=settings.lead_text_chars,
                )
                if args.skip_ai:
                    run.ai_status = "skipped"
                else:
                    llm = make_llm(settings)
                    analyzer = make_analyzer(settings, llm)
                    run.ai_status = "llm" if llm else "embeddings-only"
                    await process_articles(
                        sessionmaker,
                        analyzer,
                        run,
                        batch_size=settings.process_batch_size,
                        max_attempts=settings.max_processing_attempts,
                        stale_minutes=settings.stale_processing_minutes,
                        time_budget_seconds=settings.processing_time_budget_seconds,
                        leads=leads,
                        http=http,
                        lead_chars=settings.lead_text_chars,
                    )
            # Story Intelligence: clustering needs only embeddings (runs with --skip-ai
            # too); the multi-source analysis runs only when the local LLM is up.
            await run_story_steps(
                settings, sessionmaker, run, llm, max_batches=3, analyse=llm is not None
            )
        except Exception as exc:
            run.error("pipeline", exc)
            await run.finish(RunStatus.FAILED, message=f"{type(exc).__name__}: {exc}"[:500])
            raise
        finally:
            if llm:
                await llm.aclose()
        failed_sources = [s for s, d in run.details.items() if d.get("status") == "failed"]
        status = RunStatus.FAILED if len(failed_sources) == len(run.details) else None
        await run.finish(status)
        return 1 if status == RunStatus.FAILED else 0

    run_job(job)


if __name__ == "__main__":
    main()
