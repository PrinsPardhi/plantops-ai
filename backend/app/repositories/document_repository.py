"""Database queries for documents. Callers decide when to commit."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import Select, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import Document, DocumentStatus, GraphStatus


class DocumentRepository:
    """Only sees the documents of one tenant, so no query can forget that limit."""

    def __init__(self, session: AsyncSession, tenant_id: str) -> None:
        self._session = session
        self._tenant_id = tenant_id

    def add(self, document: Document) -> None:
        self._session.add(document)

    async def get(self, document_id: UUID) -> Document | None:
        return await self._session.scalar(self._own_documents().where(Document.id == document_id))

    async def get_by_hash(self, sha256: str) -> Document | None:
        return await self._session.scalar(self._own_documents().where(Document.sha256 == sha256))

    async def list_page(self, *, limit: int, offset: int) -> Sequence[Document]:
        """Newest first. The ID makes the order stable when two dates are equal."""
        query = (
            self._own_documents()
            .order_by(Document.created_at.desc(), Document.id)
            .limit(limit)
            .offset(offset)
        )
        return (await self._session.scalars(query)).all()

    async def list_names(self) -> list[tuple[UUID, str]]:
        """IDs and names of all documents that can be searched, newest first."""
        query = (
            select(Document.id, Document.file_name)
            .where(Document.tenant_id == self._tenant_id, Document.status == DocumentStatus.READY)
            .order_by(Document.created_at.desc(), Document.id)
        )
        return [(row.id, row.file_name) for row in await self._session.execute(query)]

    async def count(self) -> int:
        query = select(func.count()).where(Document.tenant_id == self._tenant_id)
        return await self._session.scalar(query) or 0

    async def delete(self, document: Document) -> None:
        await self._session.delete(document)

    def _own_documents(self) -> Select[Document]:
        return select(Document).where(Document.tenant_id == self._tenant_id)


async def fail_unfinished_documents(session: AsyncSession, message: str) -> None:
    """Mark every document that is not finished as failed, for all tenants."""
    await session.execute(
        update(Document)
        .where(Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING]))
        .values(status=DocumentStatus.FAILED, error_message=message)
    )
    await session.execute(
        update(Document)
        .where(Document.graph_status == GraphStatus.PROCESSING)
        .values(graph_status=GraphStatus.FAILED, graph_error=message)
    )
