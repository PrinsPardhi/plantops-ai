"""Processes one uploaded document in the background and records the result."""

import asyncio
import logging
from uuid import UUID, uuid5

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError
from app.graph.indexer import GraphIndexer
from app.ingestion.chunking import ParentSection, split_into_parents
from app.ingestion.contextualization import Contextualizer
from app.ingestion.loaders import load_document
from app.ingestion.validation import DocumentType
from app.models.document import Document, DocumentStatus
from app.models.document_section import DocumentSection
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
        parent_size: int,
        chunk_size: int,
        chunk_overlap: int,
    ) -> None:
        self._session_factory = session_factory
        self._search_index = search_index
        self._contextualizer = contextualizer
        self._graph_indexer = graph_indexer
        self._parent_size = parent_size
        self._chunk_size = chunk_size
        self._chunk_overlap = chunk_overlap

    async def run(self, document_id: UUID, content: bytes) -> None:
        """Never raises: nobody is waiting for the result, so failures go to the status."""
        async with self._session_factory() as session:
            document = await session.get(Document, document_id)
            if document is None:
                return
            document.status = DocumentStatus.PROCESSING
            await session.commit()

            try:
                await self._process(session, document, content)
                document.status = DocumentStatus.READY
                await session.commit()
            except Exception as error:
                logger.exception(
                    "Ingestion failed", extra={"context": {"document_id": str(document_id)}}
                )
                await session.rollback()
                await self._save_failure(session, document_id, error)
                return
        if self._graph_indexer:
            await self._graph_indexer.run(document_id)

    async def _process(self, session: AsyncSession, document: Document, content: bytes) -> None:
        # Parsing blocks, so it runs in a thread and the server can answer other requests.
        loaded = await asyncio.to_thread(load_document, DocumentType(document.file_type), content)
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
        self, session: AsyncSession, document_id: UUID, error: Exception
    ) -> None:
        document = await session.get(Document, document_id)
        if document is None:
            return
        try:
            await self._search_index.delete_document(document.tenant_id, document_id)
        except AppError:
            logger.warning(
                "Could not remove partial chunks",
                extra={"context": {"document_id": str(document_id)}},
            )
        document.status = DocumentStatus.FAILED
        document.error_message = (
            error.message
            if isinstance(error, AppError)
            else "An unexpected error occurred while processing the document."
        )
        await session.commit()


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
