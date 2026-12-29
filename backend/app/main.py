"""Application entry point. Run from backend/ with: uvicorn app.main:app --reload"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from sqlalchemy.exc import SQLAlchemyError

from app.api import metrics
from app.api.v1.router import api_v1_router
from app.config.settings import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.resources import Resources, create_resources
from app.mcp.app import McpServers
from app.observability.tracing import configure_tracing
from app.services.document_service import fail_interrupted_documents

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, resources: Resources | None = None) -> FastAPI:
    """Build the application. Tests pass their own settings and fake resources."""
    resolved = settings or get_settings()
    configure_logging(resolved.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        """Code before ``yield`` runs at startup, code after it at shutdown."""
        configure_tracing(resolved, "api")
        app.state.resources = resources or create_resources(resolved)
        if resolved.queue.mode == "inline":
            # Jobs in this process did not survive the restart. A Celery worker is independent.
            await _clean_up_after_restart(app.state.resources)
        async with mcp_servers.run():
            yield
        await app.state.resources.close()

    app = FastAPI(
        title=resolved.app_name,
        version=resolved.app_version,
        lifespan=lifespan,
        # The documentation helps developers, and also people who look for a weak point.
        openapi_url=None if resolved.environment == "production" else "/openapi.json",
    )
    app.dependency_overrides[get_settings] = lambda: resolved
    # The resources only exist after the startup, so the servers ask for them when needed.
    mcp_servers = McpServers(resolved, get_resources=lambda: app.state.resources)

    # The middleware added last runs first, so CORS headers are also set on error responses.
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )

    register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=resolved.api_v1_prefix)
    if resolved.observability.metrics_enabled:
        app.include_router(metrics.router)
    mcp_servers.mount(app)
    # Runs outside of all other middleware. Without "exclude_spans", every piece of a streamed
    # answer would be a span.
    FastAPIInstrumentor.instrument_app(
        app, excluded_urls="/metrics,/health,/ready", exclude_spans=["receive", "send"]
    )
    return app


async def _clean_up_after_restart(resources: Resources) -> None:
    """A database problem is only logged, so the health check stays reachable."""
    try:
        async with resources.session_factory() as session:
            await fail_interrupted_documents(session)
    except (SQLAlchemyError, OSError) as error:
        logger.warning(
            "The database is not ready. Is it running, and did you run 'alembic upgrade head'?",
            extra={"context": {"error": type(error).__name__}},
        )


app = create_app()
