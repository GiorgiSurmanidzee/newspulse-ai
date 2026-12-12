"""Admin-triggered jobs (token-protected). Uses the read-write engine."""

from app.collectors.registry import SOURCES
from app.core.config import get_settings
from app.core.database import write_sessionmaker
from app.core.logging import get_logger
from app.jobs.common import make_http
from app.services.collection import collect_all
from app.services.runs import RunRecorder
from app.services.seed import seed_reference_data

log = get_logger(__name__)


async def run_collect_job() -> None:
    settings = get_settings()
    sm = write_sessionmaker()
    try:
        async with sm() as session:
            await seed_reference_data(session)
        run = await RunRecorder(sm, "collect", "admin").start()
        run.ai_status = "not-run"
        async with make_http(settings) as http:
            await collect_all(
                sm,
                http,
                SOURCES,
                run,
                max_items=settings.max_items_per_source,
                lead_chars=settings.lead_text_chars,
            )
        await run.finish()
    except Exception:
        log.exception("admin.collect_failed")
