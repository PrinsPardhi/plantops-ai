"""The Celery worker: processes documents outside of the API.

Run from backend/ with:
    .venv\\Scripts\\python.exe -m celery -A app.jobs.worker worker --pool=solo
Windows only supports --pool=solo, which runs one job at a time. On Linux, leave it out and set
the number of processes with --concurrency. Every process has its own event loop and connections.
"""

import asyncio
import contextvars
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from celery import Celery, Task
from celery.signals import setup_logging, worker_process_shutdown, worker_ready, worker_shutdown
from prometheus_client import start_http_server
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.settings import Settings, get_settings
from app.core.exceptions import RetryLaterError
from app.core.logging import configure_logging
from app.core.request_context import request_id_var
from app.core.resources import Resources, create_resources
from app.jobs.queue import BUILD_GRAPH, PROCESS_DOCUMENT, create_celery
from app.observability.metrics import JOB_DURATION, JOBS
from app.observability.tracing import configure_tracing
from app.repositories.document_repository import find_stuck_jobs

logger = logging.getLogger(__name__)

type Job = Callable[[Resources, bool], Awaitable[bool]]


class WorkerRuntime:
    """Celery calls normal functions, our modules are asynchronous. This connects the two.

    Database connections belong to one event loop, so one loop runs all jobs of a process.
    """

    def __init__(self, create: Callable[[], Resources]) -> None:
        self._create = create
        self._runner: asyncio.Runner | None = None
        self._resources: Resources | None = None

    def run(self, job: Job, *, may_retry: bool) -> bool:
        # Created with the first job, which is after Celery has started its processes.
        self._runner = self._runner or asyncio.Runner()
        self._resources = self._resources or self._create()
        return self._runner.run(
            _as_coroutine(job(self._resources, may_retry)),
            # Otherwise every job would see the request ID and the trace of the first one.
            context=contextvars.copy_context(),
        )

    def close(self) -> None:
        if self._runner and self._resources:
            self._runner.run(self._resources.close())
            self._runner.close()
        self._runner = self._resources = None


def register_jobs(celery: Celery, settings: Settings, runtime: WorkerRuntime) -> None:
    def execute(task: Task, request_id: str | None, job: Job) -> bool:
        # The ID of the upload request, so its log lines and those of the worker belong together.
        token = request_id_var.set(request_id)
        attempt = task.request.retries + 1
        name = str(task.name).removeprefix("plantops.")
        started_at = time.perf_counter()
        outcome = "failed"
        try:
            is_done = runtime.run(job, may_retry=attempt < settings.queue.max_attempts)
            outcome = "done" if is_done else "failed"
            return is_done
        except RetryLaterError as error:
            outcome = "retry"
            raise task.retry(exc=error, countdown=settings.queue.get_delay(attempt)) from error
        finally:
            JOBS.labels(name, outcome).inc()
            JOB_DURATION.labels(name).observe(time.perf_counter() - started_at)
            request_id_var.reset(token)

    def process_document(task: Task, document_id: str, request_id: str | None = None) -> None:
        def job(resources: Resources, may_retry: bool) -> Awaitable[bool]:
            return resources.ingestion.run(UUID(document_id), may_retry=may_retry)

        if execute(task, request_id, job) and settings.graph.enabled:
            # A job of its own: if it fails, the text does not have to be processed again.
            celery.send_task(BUILD_GRAPH, args=[document_id, request_id])

    def build_graph(task: Task, document_id: str, request_id: str | None = None) -> None:
        async def job(resources: Resources, may_retry: bool) -> bool:
            if resources.graph_indexer is None:
                return False
            return await resources.graph_indexer.run(UUID(document_id), may_retry=may_retry)

        execute(task, request_id, job)

    options: dict[str, Any] = {
        "bind": True,
        "max_retries": settings.queue.max_attempts - 1,
        # Otherwise another Celery app in the same process, as in tests, would get these jobs.
        "shared": False,
    }
    celery.task(name=PROCESS_DOCUMENT, **options)(process_document)
    celery.task(name=BUILD_GRAPH, **options)(build_graph)


async def requeue_stuck_jobs(celery: Celery, settings: Settings) -> int:
    """Send jobs again that were lost, for example because Redis lost its data.

    A job that is still waiting in the queue may be sent twice. That is harmless, because a
    document can only be claimed once.
    """
    before = datetime.now(UTC) - timedelta(seconds=2 * settings.queue.job_timeout_seconds)
    engine = create_async_engine(settings.sqlalchemy_url)
    try:
        async with AsyncSession(engine) as session:
            text_ids, graph_ids = await find_stuck_jobs(session, before)
    finally:
        await engine.dispose()
    for document_id in text_ids:
        celery.send_task(PROCESS_DOCUMENT, args=[str(document_id)])
    for document_id in graph_ids:
        celery.send_task(BUILD_GRAPH, args=[str(document_id)])
    return len(text_ids) + len(graph_ids)


async def _as_coroutine[Result](awaitable: Awaitable[Result]) -> Result:
    return await awaitable


_settings = get_settings()
celery_app = create_celery(_settings)
celery_app.set_default()
_runtime = WorkerRuntime(lambda: create_resources(_settings))
register_jobs(celery_app, _settings, _runtime)


def _configure_logging(**_: object) -> None:
    configure_logging(_settings.log_level)
    configure_tracing(_settings, "worker")


def _serve_metrics() -> None:
    options = _settings.observability
    if not options.metrics_enabled:
        return
    try:
        start_http_server(options.worker_metrics_port, addr=options.worker_metrics_host)
    except OSError as error:
        # Jobs matter more than their measurements.
        logger.warning(
            "The metrics port is not available. Choose another one in .env.",
            extra={"context": {"port": options.worker_metrics_port, "error": type(error).__name__}},
        )


def _on_ready(**_: object) -> None:
    _serve_metrics()
    try:
        count = asyncio.run(requeue_stuck_jobs(celery_app, _settings))
    except (SQLAlchemyError, OSError) as error:
        logger.warning(
            "Could not look for lost jobs", extra={"context": {"error": type(error).__name__}}
        )
        return
    logger.info("Worker is ready", extra={"context": {"jobs_sent_again": count}})


def _on_shutdown(**_: object) -> None:
    _runtime.close()


# weak=False: Celery would otherwise forget the functions.
setup_logging.connect(_configure_logging, weak=False)
worker_ready.connect(_on_ready, weak=False)
worker_process_shutdown.connect(_on_shutdown, weak=False)
worker_shutdown.connect(_on_shutdown, weak=False)
