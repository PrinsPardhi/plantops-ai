"""Database queries for parent sections."""

from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document_section import DocumentSection


class SectionRepository:
    """Access is safe without a tenant, because IDs come from an already filtered search."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add_all(self, sections: Iterable[DocumentSection]) -> None:
        self._session.add_all(sections)

    async def get_texts(self, section_ids: Iterable[UUID]) -> dict[UUID, str]:
        query = select(DocumentSection.id, DocumentSection.text).where(
            DocumentSection.id.in_(list(section_ids))
        )
        return {row.id: row.text for row in await self._session.execute(query)}

    async def delete_for_document(self, document_id: UUID) -> None:
        await self._session.execute(
            delete(DocumentSection).where(DocumentSection.document_id == document_id)
        )
