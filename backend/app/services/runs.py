"""Job run bookkeeping: every scheduled job writes a `collection_runs` row so the
dashboard can display real automation history (Automation Logs page)."""

from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.logging import get_logger
from app.core.time import utcnow
from app.models import CollectionError, CollectionRun, RunStatus

log = get_logger(__name__)

MAX_ERROR_MESSAGE = 1000


@dataclass
class ErrorRecord:
    stage: str
    error_type: str
    message: str
    source_slug: str | None = None
    url: str | None = None


@dataclass
class RunRecorder:
    """Accumulates statistics in memory and persists them when the run finishes."""

    sessionmaker: async_sessionmaker[AsyncSession]
    job_type: str
    trigger: str
    run_id: int | None = None
    stats: dict[str, int] = field(default_factory=dict)
    details: dict = field(default_factory=dict)
    errors: list[ErrorRecord] = field(default_factory=list)
    ai_status: str | None = None

    async def start(self) -> "RunRecorder":
        async with self.sessionmaker() as session:
            await mark_interrupted_runs(session)
            run = CollectionRun(
                job_type=self.job_type,
                trigger=self.trigger,
                status=RunStatus.RUNNING,
                started_at=utcnow(),
                details={},
            )
            session.add(run)
            await session.commit()
            self.run_id = run.id
        log.info("run.started", run_id=self.run_id, job=self.job_type, trigger=self.trigger)
        return self

    def add(self, **counts: int) -> None:
        for key, value in counts.items():
            self.stats[key] = self.stats.get(key, 0) + value

    def error(
        self,
        stage: str,
        exc: BaseException | str,
        source_slug: str | None = None,
        url: str | None = None,
    ) -> None:
        error_type = type(exc).__name__ if isinstance(exc, BaseException) else "Error"
        self.errors.append(
            ErrorRecord(stage, error_type, str(exc)[:MAX_ERROR_MESSAGE], source_slug, url)
        )
        log.warning("run.error", stage=stage, source=source_slug, url=url, error=str(exc)[:300])

    async def finish(
        self, status: RunStatus | None = None, message: str | None = None
    ) -> RunStatus:
        if status is None:
            status = RunStatus.PARTIAL if self.errors else RunStatus.SUCCESS
        finished = utcnow()
        async with self.sessionmaker() as session:
            run = await session.get(CollectionRun, self.run_id)
            assert run is not None
            run.status = status
            run.finished_at = finished
            run.duration_ms = int((finished - run.started_at).total_seconds() * 1000)
            run.articles_discovered = self.stats.get("discovered", 0)
            run.articles_inserted = self.stats.get("inserted", 0)
            run.duplicates_skipped = self.stats.get("duplicates", 0)
            run.analyses_completed = self.stats.get("analyses_completed", 0)
            run.analyses_failed = self.stats.get("analyses_failed", 0)
            run.error_count = len(self.errors)
            run.ai_status = self.ai_status
            run.details = self.details
            run.message = message
            session.add_all(
                CollectionError(
                    run_id=run.id,
                    stage=e.stage,
                    error_type=e.error_type,
                    message=e.message,
                    source_slug=e.source_slug,
                    url=e.url,
                )
                for e in self.errors[:200]
            )
            await session.commit()
        log.info(
            "run.finished",
            run_id=self.run_id,
            status=status.value,
            **self.stats,
            errors=len(self.errors),
        )
        return status


async def mark_interrupted_runs(session: AsyncSession, older_than_hours: int = 2) -> None:
    """Runs stuck in 'running' (runner killed, timeout) are closed as failed."""
    cutoff = utcnow() - timedelta(hours=older_than_hours)
    await session.execute(
        update(CollectionRun)
        .where(CollectionRun.status == RunStatus.RUNNING, CollectionRun.started_at < cutoff)
        .values(
            status=RunStatus.FAILED,
            finished_at=utcnow(),
            message="interrupted (no finish recorded)",
        )
    )
