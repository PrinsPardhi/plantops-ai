"""Processes one uploaded document in the background and records the result."""

import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID, uuid5

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError, RetryLaterError, is_temporary
from app.core.request_context import tenant_id_var
from app.graph.indexer import GraphIndexer
from app.ingestion.chunking import ParentSection, split_into_parents
from app.ingestion.contextualization import Contextualizer
from app.ingestion.loaders import Section, load_document
from app.ingestion.untrusted_text import looks_like_instructions
from app.ingestion.validation import DocumentType
from app.models.document import Document, DocumentStatus, GraphStatus
from app.models.document_file import DocumentFile
from app.models.document_section import DocumentSection
from app.observability.metrics import SUSPICIOUS_DOCUMENTS
from app.repositories.document_repository import claim_document, find_ready_versions, get_lost_limit
from app.repositories.section_repository import SectionRepository
from app.retrieval.search_index import SearchIndex
from app.retrieval.types import ChunkRecord

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """Runs after the upload request has finished, so it opens its own database session."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        search_index: SearchIndex,
        contextualizer: Contextualizer,
        graph_indexer: GraphIndexer | None,
        timeout_seconds: float,
        parent_size: int,
        chunk_size: int,
        chunk_overlap: int,
    ) -> None:
        self._session_factory = session_factory
        self._search_index = search_index
        self._contextualizer = contextualizer
        self._graph_indexer = graph_indexer
        self._timeout_seconds = timeout_seconds
        self._parent_size = parent_size
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    async def run(self, document_id: UUID, *, may_retry: bool = False) -> bool:
        """Return whether the document is ready. Running it twice does the work only once.

        Nobody is waiting for the result, so failures go to the status. The only exception is
        RetryLaterError, and only if ``may_retry`` allows it.
        """
        async with self._session_factory() as session:
            lost_before = get_lost_limit(self._timeout_seconds)
            if not await claim_document(session, document_id, lost_before=lost_before):
                return False
            document = await session.get_one(Document, document_id)
            tenant_id = document.tenant_id
            tenant_id_var.set(tenant_id)
            try:
                async with asyncio.timeout(self._timeout_seconds):
                    await self._process(session, document)
                    await self._settle_versions(session, document)
                document.status_changed_at = datetime.now(UTC)
                await session.commit()
                return document.status == DocumentStatus.READY
            except Exception as error:
                await session.rollback()
                will_retry = may_retry and is_temporary(error)
                logger.log(
                    logging.WARNING if will_retry else logging.ERROR,
                    "Ingestion failed",
                    exc_info=None if will_retry else error,
                    extra={
                        "context": {
                            "document_id": str(document_id),
                            "error": type(error).__name__,
                            "will_retry": will_retry,
                        }
                    },
                )
                await self._save_failure(
                    session, tenant_id, document_id, error, will_retry=will_retry
                )
                if will_retry:
                    raise RetryLaterError from error
                return False

    async def _settle_versions(self, session: AsyncSession, document: Document) -> None:
        """Only the newest version stays searchable, so answers never quote outdated rules.

        This happens after the new version was indexed: until then, the old one is still used.
        """
        others = await find_ready_versions(session, document)
        if any(other.version > document.version for other in others):
            # A newer version was faster.
            await self._search_index.delete_document(document.tenant_id, document.id)
            document.status = DocumentStatus.SUPERSEDED
            return
        for other in others:
            await self._search_index.delete_document(other.tenant_id, other.id)
            if self._graph_indexer and other.graph_status != GraphStatus.NONE:
                await self._graph_indexer.remove(other)
            other.status = DocumentStatus.SUPERSEDED
        document.status = DocumentStatus.READY
        if self._graph_indexer:
            # Its job comes next. Without this, the document would look finished in between.
            document.graph_status = GraphStatus.PROCESSING

    async def _process(self, session: AsyncSession, document: Document) -> None:
        file = await session.get(DocumentFile, document.id)
        if file is None:
            raise AppError(
                "The original file is not stored. Upload it again.", code="file_not_stored"
            )
        content = file.content
        # An earlier attempt may have left parts behind.
        await self._search_index.delete_document(document.tenant_id, document.id)
        await SectionRepository(session).delete_for_document(document.id)
        # Parsing blocks, so it runs in a thread and the server can answer other requests.
        loaded = await asyncio.to_thread(load_document, DocumentType(document.file_type), content)
        _report_instructions(document, loaded.sections)
        parents = split_into_parents(
            loaded.sections,
            parent_size=self._parent_size,
            chunk_size=self._chunk_size,
            chunk_overlap=self._chunk_overlap,
        )
        contexts = await self._contextualizer.describe(
            parents, file_name=document.file_name, title=loaded.metadata.get("title")
        )
        sections = [
            DocumentSection(
                id=_create_id(document, "section", parent.index),
                document_id=document.id,
                section_index=parent.index,
                location=parent.location,
                text=parent.text,
                context=context,
            )
            for parent, context in zip(parents, contexts, strict=True)
        ]
        records = _create_records(document, parents, sections)
        await self._search_index.add(records)
        SectionRepository(session).add_all(sections)
        document.file_metadata = loaded.metadata
        document.chunk_count = len(records)

    async def _save_failure(
        self,
        session: AsyncSession,
        tenant_id: str,
        document_id: UUID,
        error: Exception,
        *,
        will_retry: bool,
    ) -> None:
        # Also if the document was deleted in the meantime: its chunks must not stay behind.
        try:
            await self._search_index.delete_document(tenant_id, document_id)
        except AppError:
            logger.warning(
                "Could not remove partial chunks",
                extra={"context": {"document_id": str(document_id)}},
            )
        document = await session.get(Document, document_id, populate_existing=True)
        if document is None:
            return
        document.status = DocumentStatus.PENDING if will_retry else DocumentStatus.FAILED
        document.status_changed_at = datetime.now(UTC)
        document.error_message = (
            error.message
            if isinstance(error, AppError)
            else "An unexpected error occurred while processing the document."
        )
        await session.commit()


def _report_instructions(document: Document, sections: list[Section]) -> None:
    """Only a report: a security manual may contain such sentences for good reasons."""
    locations = [s.location for s in sections if looks_like_instructions(s.text)]
    if locations:
        SUSPICIOUS_DOCUMENTS.inc()
        logger.warning(
            "A document contains text that looks like instructions for a model",
            extra={"context": {"document_id": str(document.id), "sections": len(locations)}},
        )


def _create_records(
    document: Document, parents: list[ParentSection], sections: list[DocumentSection]
) -> list[ChunkRecord]:
    """Create the searchable child chunks. Each one knows its parent section."""
    children = [
        (section, text)
        for parent, section in zip(parents, sections, strict=True)
        for text in parent.chunks
    ]
    return [
        ChunkRecord(
            id=_create_id(document, "chunk", index),
            tenant_id=document.tenant_id,
            document_id=document.id,
            parent_id=section.id,
            file_name=document.file_name,
            file_type=document.file_type,
            chunk_index=index,
            location=section.location,
            text=text,
            context=section.context,
        )
        for index, (section, text) in enumerate(children)
    ]


def _create_id(document: Document, kind: str, index: int) -> UUID:
    """The same part always gets the same ID, so indexing twice cannot duplicate it."""
    return uuid5(document.id, f"{kind}-{index}")
