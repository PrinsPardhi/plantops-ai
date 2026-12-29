"""Builds the graph of a document after its text has been indexed.

This is a separate step with its own status: without the graph a document can still be
searched, so a problem here must not make the whole upload fail.
"""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError, RetryLaterError, is_temporary
from app.core.request_context import tenant_id_var
from app.graph.extraction import GraphExtractor
from app.graph.repository import GraphRepository
from app.graph.validation import SourceSection
from app.models.document import Document, DocumentStatus, GraphStatus
from app.repositories.section_repository import SectionRepository

logger = logging.getLogger(__name__)


class GraphIndexer:
    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        extractor: GraphExtractor,
        repository: GraphRepository,
        timeout_seconds: float,
    ) -> None:
        self._timeout_seconds = timeout_seconds
        self._session_factory = session_factory
        self._extractor = extractor
        self._repository = repository

    async def remove(self, document: Document) -> None:
        """Remove the facts of a document that is no longer searched. The caller commits."""
        await self._repository.delete_document(document.tenant_id, document.id)
        document.graph_status = GraphStatus.NONE
        document.graph_fact_count = 0

    async def run(self, document_id: UUID, *, may_retry: bool = False) -> bool:
        """Create or replace the graph of a document. Repeating it cannot duplicate facts.

        Only raises RetryLaterError, and only if ``may_retry`` allows it.
        """
        async with self._session_factory() as session:
            document = await session.get(Document, document_id)
            # A newer version may have replaced the document in the meantime.
            if document is None or document.status != DocumentStatus.READY:
                return False
            tenant_id_var.set(document.tenant_id)
            document.graph_status = GraphStatus.PROCESSING
            document.graph_error = None
            document.status_changed_at = datetime.now(UTC)
            await session.commit()
            try:
                async with asyncio.timeout(self._timeout_seconds):
                    # Checked first, so an unreachable Neo4j does not cost any model calls.
                    await self._repository.ensure_schema()
                    rows = await SectionRepository(session).list_for_document(document_id)
                    sections = [SourceSection(row.id, row.section_index, row.text) for row in rows]
                    graph = await self._extractor.extract(document_id, sections)
                    await self._repository.replace_document(document.tenant_id, document_id, graph)
                document.graph_status = GraphStatus.READY
                document.graph_fact_count = len(graph.facts)
            except Exception as error:
                if may_retry and is_temporary(error):
                    logger.warning(
                        "Graph indexing will be repeated",
                        extra={
                            "context": {
                                "document_id": str(document_id),
                                "error": type(error).__name__,
                            }
                        },
                    )
                    raise RetryLaterError from error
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
            return document.graph_status == GraphStatus.READY
