"""Business rules for managing documents."""

import hashlib
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import AppError
from app.graph.repository import GraphRepository, GraphUnavailableError
from app.ingestion.validation import clean_file_name, validate_file
from app.models.document import Document, DocumentStatus, GraphStatus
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
    ) -> None:
        self._session = session
        self._tenant_id = tenant_id
        self._documents = DocumentRepository(session, tenant_id)
        self._sections = SectionRepository(session)
        self._search_index = search_index
        self._graph = graph
        self._max_upload_bytes = max_upload_bytes

    async def register_upload(self, raw_file_name: str | None, content: bytes) -> Document:
        """Validate the file and save it as pending. IngestionPipeline does the slow work."""
        file_name = clean_file_name(raw_file_name)
        file_type = validate_file(file_name, content, max_bytes=self._max_upload_bytes)
        # The hash depends only on the content, so a renamed copy is still a duplicate.
        sha256 = hashlib.sha256(content).hexdigest()

        existing = await self._documents.get_by_hash(sha256)
        if existing:
            if existing.status != DocumentStatus.FAILED:
                raise _duplicate_error(existing.file_name)
            # Uploading a failed document again is how the user retries it.
            # A crash during processing may have left chunks behind.
            await self._search_index.delete_document(self._tenant_id, existing.id)
            await self._documents.delete(existing)
            await self._session.flush()

        document = Document(
            tenant_id=self._tenant_id,
            file_name=file_name,
            file_type=file_type,
            size_bytes=len(content),
            sha256=sha256,
            file_metadata={},
        )
        self._documents.add(document)
        try:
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
        await self._session.commit()
        return document

    async def delete(self, document_id: UUID) -> None:
        document = await self.get(document_id)
        if (
            document.status in (DocumentStatus.PENDING, DocumentStatus.PROCESSING)
            or document.graph_status == GraphStatus.PROCESSING
        ):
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
        await self._sections.delete_for_document(document_id)
        await self._documents.delete(document)
        await self._session.commit()


async def fail_interrupted_documents(session: AsyncSession) -> None:
    """Call at startup: background work does not survive a restart of the server."""
    await fail_unfinished_documents(
        session, "Processing was interrupted by a restart. Upload the file again."
    )
    await session.commit()


def _duplicate_error(file_name: str) -> AppError:
    return AppError(
        f'This file has already been uploaded as "{file_name}".',
        code="duplicate_document",
        status_code=409,
    )
