"""Database queries for documents. Callers decide when to commit."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentStatus


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    def add(self, document: Document) -> None:
        self._session.add(document)

    async def get(self, document_id: UUID) -> Document | None:
        return await self._session.get(Document, document_id)

    async def get_by_hash(self, sha256: str) -> Document | None:
        return await self._session.scalar(select(Document).where(Document.sha256 == sha256))

    async def list_page(self, *, limit: int, offset: int) -> Sequence[Document]:
        """Newest first. The ID makes the order stable when two dates are equal."""
        query = (
            select(Document)
            .order_by(Document.created_at.desc(), Document.id)
            .limit(limit)
            .offset(offset)
        )
        return (await self._session.scalars(query)).all()

    async def count(self) -> int:
        return await self._session.scalar(select(func.count()).select_from(Document)) or 0

    async def delete(self, document: Document) -> None:
        await self._session.delete(document)

    async def fail_unfinished(self, message: str) -> None:
        """Mark every document that is not finished as failed."""
        await self._session.execute(
            update(Document)
            .where(Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING]))
            .values(status=DocumentStatus.FAILED, error_message=message)
        )
