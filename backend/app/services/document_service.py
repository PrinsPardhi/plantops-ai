"""Business rules for managing documents."""

import hashlib
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.graph.repository import GraphRepository, GraphUnavailableError
from app.ingestion.validation import clean_file_name, validate_file
from app.jobs.queue import JobQueue
from app.models.document import Document, DocumentStatus, GraphStatus
from app.models.document_file import DocumentFile
from app.models.document_section import DocumentSection
from app.repositories.document_repository import DocumentRepository, fail_unfinished_documents
from app.repositories.section_repository import SectionRepository
from app.retrieval.search_index import SearchIndex


class DocumentService:
    def __init__(
        self,
        session: AsyncSession,
        *,
        tenant_id: str,
        search_index: SearchIndex,
        graph: GraphRepository | None,
        max_upload_bytes: int,
        job_timeout_seconds: float = 900,
    ) -> None:
        self._job_timeout_seconds = job_timeout_seconds
        self._session = session
        self._tenant_id = tenant_id
        self._documents = DocumentRepository(session, tenant_id)
        self._sections = SectionRepository(session)
        self._search_index = search_index
        self._graph = graph
        self._max_upload_bytes = max_upload_bytes

    async def upload(self, raw_file_name: str | None, content: bytes, queue: JobQueue) -> Document:
        document = await self.register_upload(raw_file_name, content)
        await self._start_processing(document, queue)
        return document

    async def retry(self, document_id: UUID, queue: JobQueue) -> Document:
        """Process a failed document again, or one whose job was lost."""
        document = await self.get(document_id)
        if document.status != DocumentStatus.FAILED and not self._is_lost(document):
            raise AppError(
                "Only a failed document can be processed again.",
                code="document_not_failed",
                status_code=409,
            )
        document.status = DocumentStatus.PENDING
        document.status_changed_at = datetime.now(UTC)
        document.error_message = None
        await self._session.commit()
        await self._start_processing(document, queue)
        return document

    async def rebuild_graph(self, document_id: UUID, queue: JobQueue) -> Document:
        document = await self.start_graph_rebuild(document_id)
        try:
            await queue.build_graph(document_id)
        except AppError as error:
            document.graph_status = GraphStatus.FAILED
            document.graph_error = error.message
            await self._session.commit()
            raise
        return document

    async def _start_processing(self, document: Document, queue: JobQueue) -> None:
        try:
            await queue.process_document(document.id)
        except AppError as error:
            # The file is saved, so "Try again" is enough once the queue is back.
            document.status = DocumentStatus.FAILED
            document.error_message = error.message
            await self._session.commit()
            raise

    async def register_upload(self, raw_file_name: str | None, content: bytes) -> Document:
        """Validate the file and save it as pending. IngestionPipeline does the slow work.

        Another file with a known name becomes the next version of that document.
        """
        file_name = clean_file_name(raw_file_name)
        file_type = validate_file(file_name, content, max_bytes=self._max_upload_bytes)
        # The hash depends only on the content, so a renamed copy is still a duplicate.
        sha256 = hashlib.sha256(content).hexdigest()

        existing = await self._documents.get_by_hash(sha256)
        if existing:
            if existing.status not in (DocumentStatus.FAILED, DocumentStatus.SUPERSEDED):
                raise _duplicate_error(existing.file_name)
            # Uploading an old version again makes it the newest one.
            # A crash during processing may have left chunks behind.
            await self._search_index.delete_document(self._tenant_id, existing.id)
            await self._delete_rows(existing)
            await self._session.flush()

        document = Document(
            tenant_id=self._tenant_id,
            file_name=file_name,
            file_type=file_type,
            size_bytes=len(content),
            sha256=sha256,
            version=await self._documents.get_newest_version(file_name) + 1,
            file_metadata={},
        )
        self._documents.add(document)
        try:
            await self._session.flush()
            self._session.add(DocumentFile(document_id=document.id, content=content))
            await self._session.commit()
        except IntegrityError as error:
            # The same file was uploaded twice at the same moment.
            await self._session.rollback()
            raise _duplicate_error(file_name) from error
        await self._session.refresh(document)
        return document

    async def list_page(self, *, limit: int, offset: int) -> tuple[Sequence[Document], int]:
        documents = await self._documents.list_page(limit=limit, offset=offset)
        return documents, await self._documents.count()

    async def get(self, document_id: UUID) -> Document:
        document = await self._documents.get(document_id)
        if document is None:
            raise AppError(
                "The document does not exist.", code="document_not_found", status_code=404
            )
        return document

    async def read(self, document_id: UUID) -> tuple[Document, Sequence[DocumentSection]]:
        document = await self.get(document_id)
        return document, await self._sections.list_for_document(document_id)

    async def start_graph_rebuild(self, document_id: UUID) -> Document:
        """Check that the graph may be built again. GraphIndexer does the slow work."""
        document = await self.get(document_id)
        if self._graph is None:
            raise AppError(
                "The knowledge graph is switched off.", code="graph_disabled", status_code=503
            )
        if (
            document.status != DocumentStatus.READY
            or document.graph_status == GraphStatus.PROCESSING
        ):
            raise AppError(
                "The document is still being processed.",
                code="document_processing",
                status_code=409,
            )
        document.graph_status = GraphStatus.PROCESSING
        document.status_changed_at = datetime.now(UTC)
        await self._session.commit()
        return document

    async def delete(self, document_id: UUID) -> None:
        document = await self.get(document_id)
        is_unfinished = (
            document.status in (DocumentStatus.PENDING, DocumentStatus.PROCESSING)
            or document.graph_status == GraphStatus.PROCESSING
        )
        if is_unfinished and not self._is_lost(document):
            raise AppError(
                "The document is still being processed. Delete it when processing has finished.",
                code="document_processing",
                status_code=409,
            )
        # Indexes go first: if this fails, the document stays visible and can be deleted again.
        if document.graph_status == GraphStatus.READY:
            if self._graph is None:
                # Its facts would stay in Neo4j and come back when the graph is switched on.
                raise GraphUnavailableError
            await self._graph.delete_document(self._tenant_id, document_id)
        await self._search_index.delete_document(self._tenant_id, document_id)
        await self._delete_rows(document)
        await self._session.commit()

    async def _delete_rows(self, document: Document) -> None:
        await self._sections.delete_for_document(document.id)
        await self._session.execute(
            delete(DocumentFile).where(DocumentFile.document_id == document.id)
        )
        await self._documents.delete(document)

    def _is_lost(self, document: Document) -> bool:
        """Unfinished for longer than any job may take."""
        changed_at = document.status_changed_at
        if changed_at.tzinfo is None:
            # SQLite does not store the time zone. It is always UTC.
            changed_at = changed_at.replace(tzinfo=UTC)
        is_unfinished = document.status in (
            DocumentStatus.PENDING,
            DocumentStatus.PROCESSING,
        ) or (document.graph_status == GraphStatus.PROCESSING)
        limit = timedelta(seconds=2 * self._job_timeout_seconds)
        return is_unfinished and changed_at < datetime.now(UTC) - limit


async def fail_interrupted_documents(session: AsyncSession) -> None:
    """Call at startup: background work does not survive a restart of the server."""
    await fail_unfinished_documents(session, "Processing was interrupted by a restart. Try again.")
    await session.commit()


def _duplicate_error(file_name: str) -> AppError:
    return AppError(
        f'This file has already been uploaded as "{file_name}".',
        code="duplicate_document",
        status_code=409,
    )
