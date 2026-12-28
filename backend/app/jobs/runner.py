"""Runs the jobs of a document completely, including further attempts, in this process."""

import asyncio
from collections.abc import Awaitable, Callable
from uuid import UUID

from app.config.queue import QueueSettings
from app.core.exceptions import RetryLaterError
from app.graph.indexer import GraphIndexer
from app.ingestion.pipeline import IngestionPipeline


class JobRunner:
    """Used without a worker, and by the evaluation commands."""

    def __init__(
        self,
        pipeline: IngestionPipeline,
        graph_indexer: GraphIndexer | None,
        settings: QueueSettings,
    ) -> None:
        self._pipeline = pipeline
        self._graph_indexer = graph_indexer
        self._settings = settings

    async def process_document(self, document_id: UUID) -> None:
        if await self._repeat(self._pipeline.run, document_id):
            await self.build_graph(document_id)

    async def build_graph(self, document_id: UUID) -> None:
        if self._graph_indexer:
            await self._repeat(self._graph_indexer.run, document_id)

    async def _repeat(self, job: Callable[..., Awaitable[bool]], document_id: UUID) -> bool:
        attempt = 1
        while True:
            try:
                return await job(document_id, may_retry=attempt < self._settings.max_attempts)
            except RetryLaterError:
                await asyncio.sleep(self._settings.get_delay(attempt))
                attempt += 1
