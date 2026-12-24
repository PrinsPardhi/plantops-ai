"""Processes one uploaded document in the background and records the result."""

import asyncio
import logging
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.ai.interfaces import EmbeddingProvider
from app.core.exceptions import AppError
from app.ingestion.chunking import Chunk, split_into_chunks
from app.ingestion.loaders import load_document
from app.ingestion.validation import DocumentType
from app.models.document import Document, DocumentStatus
from app.retrieval.vector_store import VectorStore

logger = logging.getLogger(__name__)


class IngestionPipeline:
    """Runs after the upload request has finished, so it opens its own database session."""

    def __init__(
        self,
        *,
        session_factory: async_sessionmaker[AsyncSession],
        embeddings: EmbeddingProvider,
        vector_store: VectorStore,
        chunk_size: int,
        chunk_overlap: int,
    ) -> None:
        self._session_factory = session_factory
        self._embeddings = embeddings
        self._vector_store = vector_store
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
                await self._process(document, content)
                document.status = DocumentStatus.READY
            except Exception as error:
                logger.exception(
                    "Ingestion failed", extra={"context": {"document_id": str(document_id)}}
                )
                await self._remove_partial_chunks(document_id)
                document.status = DocumentStatus.FAILED
                document.chunk_count = 0
                document.error_message = (
                    error.message
                    if isinstance(error, AppError)
                    else "An unexpected error occurred while processing the document."
                )
            await session.commit()

    async def _process(self, document: Document, content: bytes) -> None:
        # Parsing blocks, so it runs in a thread and the server can answer other requests.
        loaded = await asyncio.to_thread(load_document, DocumentType(document.file_type), content)
        chunks = split_into_chunks(
            loaded.sections, size=self._chunk_size, overlap=self._chunk_overlap
        )
        vectors = await self._embeddings.embed_documents(
            [_text_to_embed(document.file_name, chunk) for chunk in chunks]
        )
        await self._vector_store.add(
            document_id=document.id,
            file_name=document.file_name,
            file_type=document.file_type,
            chunks=chunks,
            vectors=vectors,
        )
        document.file_metadata = loaded.metadata
        document.chunk_count = len(chunks)

    async def _remove_partial_chunks(self, document_id: UUID) -> None:
        try:
            await self._vector_store.delete_document(document_id)
        except AppError:
            logger.warning(
                "Could not remove partial chunks",
                extra={"context": {"document_id": str(document_id)}},
            )


def _text_to_embed(file_name: str, chunk: Chunk) -> str:
    """Add context that the chunk itself may lack.

    "Coolant flow was reduced" does not say which machine it is about, but the file name
    "EL-8 maintenance report.pdf" often does.
    """
    return "\n".join(filter(None, [file_name, chunk.location, chunk.text]))
