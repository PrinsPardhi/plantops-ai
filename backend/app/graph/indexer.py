"""Builds the graph of a document after its text has been indexed.

This is a separate step with its own status: without the graph a document can still be
searched, so a problem here must not make the whole upload fail.
"""

import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError
from app.graph.extraction import GraphExtractor
from app.graph.repository import GraphRepository
from app.graph.validation import SourceSection
from app.models.document import Document, GraphStatus
from app.repositories.section_repository import SectionRepository

logger = logging.getLogger(__name__)


class GraphIndexer:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        extractor: GraphExtractor,
        repository: GraphRepository,
    ) -> None:
        self._session_factory = session_factory
        self._extractor = extractor
        self._repository = repository

    async def run(self, document_id: UUID) -> None:
        """Create or replace the graph of a document. Never raises, like the ingestion."""
        async with self._session_factory() as session:
            document = await session.get(Document, document_id)
            if document is None:
                return
            document.graph_status = GraphStatus.PROCESSING
            document.graph_error = None
            await session.commit()
            try:
                # Checked first, so an unreachable Neo4j does not cost any model calls.
                await self._repository.ensure_schema()
                rows = await SectionRepository(session).list_for_document(document_id)
                sections = [SourceSection(row.id, row.section_index, row.text) for row in rows]
                graph = await self._extractor.extract(document_id, sections)
                await self._repository.replace_document(document.tenant_id, document_id, graph)
                document.graph_status = GraphStatus.READY
                document.graph_fact_count = len(graph.facts)
            except Exception as error:
                logger.exception(
                    "Graph indexing failed", extra={"context": {"document_id": str(document_id)}}
                )
                document.graph_status = GraphStatus.FAILED
                document.graph_error = (
                    error.message
                    if isinstance(error, AppError)
                    else "An unexpected error occurred while building the graph."
                )
            await session.commit()
