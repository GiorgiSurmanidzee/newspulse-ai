"""Daily job: report for the previous Tbilisi day, prepared briefings, storage pruning.

    python -m app.jobs.report [--date 2026-12-11] [--backfill 3] [--skip-briefings]

Without LLM_BASE_URL the report still gets its statistics and rule-selected
developments, but no generated summary, and briefings are left unchanged.
"""

from datetime import date, timedelta

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.prompts import load_prompt
from app.core.config import Settings
from app.core.time import tbilisi_today
from app.jobs.common import base_parser, make_llm, run_job
from app.models import RunStatus
from app.services.reports import build_daily_report, prune_if_needed, refresh_briefings
from app.services.runs import RunRecorder


def main() -> None:
    parser = base_parser(__doc__ or "")
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    parser.add_argument(
        "--backfill", type=int, default=1, help="Days to (re)build, ending at --date."
    )
    parser.add_argument("--skip-briefings", action="store_true")
    args = parser.parse_args()

    async def job(settings: Settings, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
        run = await RunRecorder(sessionmaker, "report", args.trigger).start()
        llm = make_llm(settings)
        run.ai_status = "llm" if llm else "no-llm"
        last = args.date or tbilisi_today() - timedelta(days=1)
        try:
            for offset in range(max(1, min(args.backfill, 31)) - 1, -1, -1):
                day = last - timedelta(days=offset)
                version = (
                    f"{llm.model_name}|{load_prompt('daily_report_v1').version}" if llm else None
                )
                try:
                    async with sessionmaker() as session:
                        report = await build_daily_report(session, day, llm, version)
                    run.add(reports=1 if report else 0)
                    run.details[f"report:{day}"] = {
                        "status": "ok" if report else "no_articles",
                        "summary": report.summary_method if report else None,
                    }
                except Exception as exc:
                    run.error("report", exc)
            if llm and not args.skip_briefings:
                version = f"{llm.model_name}|{load_prompt('rag_answer_v1').version}"
                async with sessionmaker() as session:
                    outcome = await refresh_briefings(session, llm, version)
                run.details["briefings"] = outcome
                for key, mode in outcome.items():
                    if mode == "failed":
                        run.error("briefing", RuntimeError(f"briefing {key} not grounded"))
            async with sessionmaker() as session:
                run.details["storage"] = await prune_if_needed(session)
        except Exception as exc:
            run.error("report", exc)
            await run.finish(RunStatus.FAILED, message=f"{type(exc).__name__}: {exc}"[:500])
            raise
        finally:
            if llm:
                await llm.aclose()
        await run.finish()
        return 0

    run_job(job)


if __name__ == "__main__":
    main()
