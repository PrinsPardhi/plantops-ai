"""Database queries for documents. Callers decide when to commit."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import Select, and_, func, or_, select, update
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

    async def get_newest_version(self, file_name: str) -> int:
        """0 if there is no document with this name."""
        query = select(func.max(Document.version)).where(
            Document.tenant_id == self._tenant_id, Document.file_name == file_name
        )
        return await self._session.scalar(query) or 0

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


def get_lost_limit(job_timeout_seconds: float) -> datetime:
    """Unfinished jobs from before this time were lost, for example in a crash.

    Everyone has to use this one rule. Otherwise a job could be sent again, but refused.
    """
    return datetime.now(UTC) - timedelta(seconds=2 * job_timeout_seconds)


async def claim_document(
    session: AsyncSession, document_id: UUID, *, lost_before: datetime
) -> bool:
    """Change the status to processing. False if another job has this document or finished it.

    One UPDATE decides, so two workers can never process the same document at the same time.
    """
    result = await session.execute(
        update(Document)
        .where(
            Document.id == document_id,
            or_(
                Document.status == DocumentStatus.PENDING,
                and_(
                    Document.status == DocumentStatus.PROCESSING,
                    Document.status_changed_at < lost_before,
                ),
            ),
        )
        .values(
            status=DocumentStatus.PROCESSING,
            status_changed_at=datetime.now(UTC),
            error_message=None,
        )
        .returning(Document.id)
    )
    is_claimed = result.scalar_one_or_none() is not None
    await session.commit()
    return is_claimed


async def find_ready_versions(session: AsyncSession, document: Document) -> Sequence[Document]:
    """Other versions of the same file that can still be searched."""
    query = select(Document).where(
        Document.tenant_id == document.tenant_id,
        Document.file_name == document.file_name,
        Document.id != document.id,
        Document.status == DocumentStatus.READY,
    )
    return (await session.scalars(query)).all()


async def find_stuck_jobs(
    session: AsyncSession, before: datetime
) -> tuple[Sequence[UUID], Sequence[UUID]]:
    """Documents of all tenants whose text, or whose graph, has been unfinished since then."""
    query = select(Document.id).where(Document.status_changed_at < before)
    text = query.where(Document.status.in_([DocumentStatus.PENDING, DocumentStatus.PROCESSING]))
    graph = query.where(
        Document.status == DocumentStatus.READY, Document.graph_status == GraphStatus.PROCESSING
    )
    return (await session.scalars(text)).all(), (await session.scalars(graph)).all()


async def mark_for_processing(session: AsyncSession, tenant_id: str | None) -> Sequence[UUID]:
    """Every current document has to be processed again. None means all tenants."""
    query = update(Document).where(Document.status == DocumentStatus.READY)
    if tenant_id is not None:
        query = query.where(Document.tenant_id == tenant_id)
    result = await session.scalars(
        query.values(
            status=DocumentStatus.PENDING, status_changed_at=datetime.now(UTC), error_message=None
        ).returning(Document.id)
    )
    document_ids = result.all()
    await session.commit()
    return document_ids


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
