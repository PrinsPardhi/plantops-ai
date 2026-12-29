"""The page that Prometheus reads.

It has no sign-in, like in most applications, and contains no names or texts. A reverse proxy must
not make it public.
"""

import asyncio
import logging

import redis
from fastapi import APIRouter, Request, Response
from opentelemetry.instrumentation.utils import suppress_instrumentation
from prometheus_client import REGISTRY
from prometheus_client.exposition import choose_encoder
from sqlalchemy.exc import SQLAlchemyError

from app.core.resources import Resources
from app.dependencies.resources import ResourcesDep
from app.dependencies.settings import SettingsDep
from app.observability.metrics import EVALUATION_SCORE, QUEUE_BACKLOG
from app.repositories.quality_repository import find_latest_evaluation

logger = logging.getLogger(__name__)

router = APIRouter(include_in_schema=False)


@router.get("/metrics")
async def read_metrics(
    request: Request, resources: ResourcesDep, settings: SettingsDep
) -> Response:
    # Prometheus asks every few seconds. That would fill the traces.
    with suppress_instrumentation():
        if settings.queue.mode == "celery":
            await asyncio.to_thread(_measure_backlog, settings.redis_dsn, settings.queue.name)
        await _load_evaluation(resources)
    # Prometheus prefers OpenMetrics, which also says when a counter started. Without it, the very
    # first error or rating would be missing in the dashboards.
    encode, content_type = choose_encoder(request.headers.get("accept", ""))
    return Response(encode(REGISTRY), headers={"Content-Type": content_type})


def _measure_backlog(url: str, queue: str) -> None:
    try:
        with redis.Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1) as connection:
            QUEUE_BACKLOG.set(connection.llen(queue))
    except redis.RedisError:
        # A gap in the chart is better than an old value that looks current.
        QUEUE_BACKLOG.set(float("nan"))


async def _load_evaluation(resources: Resources) -> None:
    try:
        async with resources.session_factory() as session:
            evaluation = await find_latest_evaluation(session)
    except (SQLAlchemyError, OSError) as error:
        logger.warning(
            "Could not read the latest evaluation",
            extra={"context": {"error": type(error).__name__}},
        )
        return
    for metric, value in (evaluation.scores if evaluation else {}).items():
        EVALUATION_SCORE.labels(metric).set(value)
