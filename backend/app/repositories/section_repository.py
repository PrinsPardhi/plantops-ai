"""Database queries for parent sections."""

from collections.abc import Iterable, Sequence
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document
from app.models.document_section import DocumentSection
from app.retrieval.types import SearchFilter


class SectionRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add_all(self, sections: Iterable[DocumentSection]) -> None:
        self._session.add_all(sections)

    async def list_for_document(self, document_id: UUID) -> Sequence[DocumentSection]:
        query = (
            select(DocumentSection)
            .where(DocumentSection.document_id == document_id)
            .order_by(DocumentSection.section_index)
        )
        return (await self._session.scalars(query)).all()

    async def find_with_documents(
        self, section_ids: Iterable[UUID], filters: SearchFilter
    ) -> dict[UUID, tuple[DocumentSection, Document]]:
        """Load sections with their documents, but only those that the filter allows."""
        query = (
            select(DocumentSection, Document)
            .join(Document, Document.id == DocumentSection.document_id)
            .where(
                DocumentSection.id.in_(list(section_ids)), Document.tenant_id == filters.tenant_id
            )
        )
        if filters.document_ids:
            query = query.where(Document.id.in_(filters.document_ids))
        if filters.file_types:
            query = query.where(Document.file_type.in_(filters.file_types))
        rows = await self._session.execute(query)
        return {section.id: (section, document) for section, document in rows}

    async def get_texts(self, section_ids: Iterable[UUID]) -> dict[UUID, str]:
        """Safe without a tenant, because the IDs come from an already filtered search."""
        query = select(DocumentSection.id, DocumentSection.text).where(
            DocumentSection.id.in_(list(section_ids))
        )
        return {row.id: row.text for row in await self._session.execute(query)}

    async def delete_for_document(self, document_id: UUID) -> None:
        await self._session.execute(
            delete(DocumentSection).where(DocumentSection.document_id == document_id)
        )
