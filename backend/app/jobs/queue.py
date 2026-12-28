"""Hands jobs over, so nobody has to wait for them in a request.

Services only know ``JobQueue``. The settings decide which implementation they get.
"""

import asyncio
from typing import Protocol
from uuid import UUID

from celery import Celery
from fastapi import BackgroundTasks
from kombu.exceptions import OperationalError
from redis.exceptions import RedisError

from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.request_context import request_id_var
from app.jobs.runner import JobRunner

PROCESS_DOCUMENT = "plantops.process_document"
BUILD_GRAPH = "plantops.build_graph"


class JobQueue(Protocol):
    async def process_document(self, document_id: UUID) -> None: ...

    async def build_graph(self, document_id: UUID) -> None: ...


class InlineQueue:
    """Runs jobs in the API process, after the response has been sent."""

    def __init__(self, background_tasks: BackgroundTasks, runner: JobRunner) -> None:
        self._background_tasks = background_tasks
        self._runner = runner

    async def process_document(self, document_id: UUID) -> None:
        self._background_tasks.add_task(self._runner.process_document, document_id)

    async def build_graph(self, document_id: UUID) -> None:
        self._background_tasks.add_task(self._runner.build_graph, document_id)


class CeleryQueue:
    """Sends jobs to the worker in app/jobs/worker.py."""

    def __init__(self, celery: Celery) -> None:
        self._celery = celery

    async def process_document(self, document_id: UUID) -> None:
        await self._send(PROCESS_DOCUMENT, document_id)

    async def build_graph(self, document_id: UUID) -> None:
        await self._send(BUILD_GRAPH, document_id)

    async def _send(self, job: str, document_id: UUID) -> None:
        # Only the ID is sent. The worker reads everything else from the database.
        arguments = [str(document_id), request_id_var.get()]
        try:
            # Celery has no asynchronous client, so the call runs in a thread.
            await asyncio.to_thread(self._celery.send_task, job, args=arguments, retry=False)
        except (OperationalError, RedisError, OSError) as error:
            raise AppError(
                "The job queue is not available right now.",
                code="queue_unavailable",
                status_code=503,
            ) from error


def create_celery(settings: Settings) -> Celery:
    """The connection to the queue. It opens with the first job."""
    options = settings.queue
    # A worker creates its resources, and with them a second connection like this one. If that one
    # became the current app, the worker would no longer find its jobs.
    celery = Celery("plantops", broker=settings.redis_dsn, set_as_current=False)
    celery.conf.update(
        task_default_queue=options.name,
        # The status in the database is the result, so nothing is stored in Redis.
        task_ignore_result=True,
        # A job is removed from the queue when it is done, not when it starts. If the worker
        # crashes, Redis offers the job again after the visibility timeout. That has to be longer
        # than any job, otherwise a second worker would start a job that is still running.
        task_acks_late=True,
        worker_prefetch_multiplier=1,
        broker_transport_options={
            "visibility_timeout": int(2 * options.job_timeout_seconds + 60),
            "socket_connect_timeout": 3,
        },
        broker_connection_retry_on_startup=True,
    )
    return celery
