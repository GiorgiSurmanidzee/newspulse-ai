"""FastAPI application factory.

Run locally:  uv run uvicorn app.main:app --reload
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler  # noqa: F401  (handler registered in errors)
from slowapi.middleware import SlowAPIMiddleware

from app import __version__
from app.ai.providers import OpenAICompatibleProvider
from app.api.v1.routes import admin, router
from app.core.config import get_settings
from app.core.database import dispose_engines
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.security import SecurityHeadersMiddleware, limiter
from app.schemas.api import HealthOut

DESCRIPTION = """
NewsPulse AI collects Georgian news from public sources, analyses it with free,
locally-run models, and exposes analytics, reports and source-grounded search.

* All data is real and collected by scheduled jobs; nothing is mocked.
* Publisher excerpts are only returned where the source's terms permit it.
* `POST /api/v1/ai/search` is rate-limited.
"""


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown hook: create shared clients once, close them on exit."""
    settings = get_settings()
    configure_logging(settings.log_level, json=settings.is_production)
    app.state.llm = (
        OpenAICompatibleProvider(
            settings.llm_base_url,
            settings.llm_model,
            api_key=settings.llm_api_key.get_secret_value() if settings.llm_api_key else None,
            timeout=45,
        )
        if settings.llm_base_url
        else None
    )
    yield
    if app.state.llm:
        await app.state.llm.aclose()
    await dispose_engines()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="NewsPulse AI API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )
    app.state.limiter = limiter
    register_error_handlers(app)
    app.add_middleware(SlowAPIMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,  # explicit list, never "*"
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
        max_age=3600,
    )

    @app.get("/health", response_model=HealthOut, tags=["health"])
    async def health() -> HealthOut:
        """Liveness probe. Deliberately does NOT query the database, so Render's frequent
        health checks don't keep the serverless Neon compute awake (free-tier hours)."""
        return HealthOut(status="ok", version=__version__, environment=settings.environment)

    app.include_router(router)
    app.include_router(admin)
    return app


app = create_app()
