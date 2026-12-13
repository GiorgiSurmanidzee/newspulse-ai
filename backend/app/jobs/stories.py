"""Story Intelligence job: cluster unassigned articles, then (with an LLM) analyse stories.

    python -m app.jobs.stories [--max-batches 20] [--skip-analysis]

The scheduled pipeline runs the same two steps after processing; this command is for
backfills and manual runs. Clustering needs only the embedding model.
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.jobs.common import base_parser, make_llm, run_job
from app.models import RunStatus
from app.services.runs import RunRecorder
from app.services.stories import ClusterParams, cluster_new_articles


async def run_story_steps(
    settings: Settings,
    sessionmaker: async_sessionmaker[AsyncSession],
    run: RunRecorder,
    llm,
    max_batches: int = 1,
    analyse: bool = True,
    time_budget_seconds: int | None = None,
) -> None:
    """Cluster, then analyse. Shared by this command and the pipeline job."""
    from app.ai.embeddings import get_embedder
    from app.services.story_analysis import analyse_stories

    totals = {"clustered": 0, "new_stories": 0, "joined": 0, "embedded": 0, "deferred": 0}
    try:
        embedder = get_embedder(settings.story_embedding_model)
        params = ClusterParams.from_settings(settings)
        for _ in range(max(1, max_batches)):
            stats = await cluster_new_articles(
                sessionmaker,
                embedder,
                params,
                batch_size=settings.story_batch_size,
                center_days=settings.story_center_days,
                center_min_vectors=settings.story_center_min_vectors,
            )
            for k, v in stats.items():
                totals[k] += v
            if stats["deferred"] or stats["clustered"] < settings.story_batch_size:
                break
    except Exception as exc:
        run.error("stories", exc)
    run.details["stories"] = totals
    if llm is None or not analyse:
        return
    try:
        outcome = await analyse_stories(
            sessionmaker,
            llm,
            max_stories=settings.story_analysis_max_per_run,
            max_attempts=settings.story_analysis_max_attempts,
            time_budget_seconds=time_budget_seconds or settings.story_analysis_budget_seconds,
        )
        run.details["story_analysis"] = outcome
    except Exception as exc:
        run.error("story_analysis", exc)


def main() -> None:
    parser = base_parser(__doc__ or "")
    parser.add_argument("--max-batches", type=int, default=20)
    parser.add_argument("--skip-analysis", action="store_true")
    args = parser.parse_args()

    async def job(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        run = await RunRecorder(sessionmaker, "stories", args.trigger).start()
        llm = None if args.skip_analysis else make_llm(settings)
        run.ai_status = "llm" if llm else "embeddings-only"
        try:
            await run_story_steps(
                settings,
                sessionmaker,
                run,
                llm,
                max_batches=args.max_batches,
                analyse=not args.skip_analysis,
            )
        finally:
            if llm:
                await llm.aclose()
        await run.finish(RunStatus.FAILED if run.details.get("stories") is None else None)
        return 0

    run_job(job)


if __name__ == "__main__":
    main()
