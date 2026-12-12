"""Collect articles from all enabled sources (no AI).

python -m app.jobs.collect [--trigger manual]
"""

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.collectors.registry import SOURCES
from app.core.config import Settings
from app.jobs.common import base_parser, make_http, run_job
from app.services.collection import collect_all
from app.services.runs import RunRecorder
from app.services.seed import seed_reference_data


def main() -> None:
    parser = base_parser(__doc__ or "")
    parser.add_argument("--max-items", type=int, default=None)
    args = parser.parse_args()

    async def job(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        async with sessionmaker() as session:
            await seed_reference_data(session)
        run = await RunRecorder(sessionmaker, "collect", args.trigger).start()
        run.ai_status = "not-run"
        async with make_http(settings) as http:
            await collect_all(
                sessionmaker,
                http,
                SOURCES,
                run,
                max_items=args.max_items or settings.max_items_per_source,
                lead_chars=settings.lead_text_chars,
            )
        await run.finish()
        return 0

    run_job(job)


if __name__ == "__main__":
    main()
