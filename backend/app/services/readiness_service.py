"""Finds out whether the services that the API depends on can be reached."""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from opentelemetry.instrumentation.utils import suppress_instrumentation
from redis.asyncio import Redis
from sqlalchemy import text

from app.config.settings import Settings
from app.core.resources import Resources

logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 3
# Without these, no question can be answered. Without the others, some functions are missing.
REQUIRED = frozenset({"postgres", "qdrant"})


async def check_services(resources: Resources, settings: Settings) -> dict[str, bool]:
    """Ask all of them at the same time. True means that the service answered."""

    async def ask_postgres() -> None:
        async with resources.engine.connect() as connection:
            await connection.execute(text("SELECT 1"))

    async def ask_redis() -> None:
        async with Redis.from_url(settings.redis_dsn) as redis:
            await redis.execute_command("PING")  # type: ignore[no-untyped-call]

    checks: dict[str, Callable[[], Awaitable[object]]] = {
        "postgres": ask_postgres,
        "qdrant": resources.qdrant.get_collections,
    }
    if settings.queue.mode == "celery" or settings.limits.store == "redis":
        checks["redis"] = ask_redis
    if settings.graph.enabled:
        checks["neo4j"] = resources.neo4j.verify_connectivity

    # Asked every few seconds, which would fill the traces.
    with suppress_instrumentation():
        results = await asyncio.gather(*(_is_available(*check) for check in checks.items()))
    return dict(zip(checks, results, strict=True))


async def _is_available(name: str, ask: Callable[[], Awaitable[object]]) -> bool:
    try:
        async with asyncio.timeout(TIMEOUT_SECONDS):
            await ask()
    except Exception as error:  # Every client library has errors of its own.
        logger.warning(
            "A service is not available",
            extra={"context": {"service": name, "error": type(error).__name__}},
        )
        return False
    return True
