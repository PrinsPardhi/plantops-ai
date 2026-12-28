"""Reads manufacturing data of one tenant, and saves maintenance tasks after an approval."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import AppError
from app.manufacturing.queries import DataQuery, DataTable, build_statement
from app.models.manufacturing import Machine, MaintenanceTask

QUERY_TIMEOUT_MS = 5000


class ManufacturingService:
    """Opens its own sessions, because several agents can use it at the same time."""

    def __init__(self, session_factory: async_sessionmaker[AsyncSession], tenant_id: str) -> None:
        self._session_factory = session_factory
        self._tenant_id = tenant_id

    async def run_query(self, query: DataQuery) -> DataTable:
        async with self._session() as session:
            await _make_read_only(session)
            result = await session.execute(build_statement(query, self._tenant_id))
            return DataTable(query, list(result.keys()), [tuple(row) for row in result])

    async def has_machine(self, code: str) -> bool:
        async with self._session() as session:
            return await session.get(Machine, (self._tenant_id, code)) is not None

    async def create_task(
        self, task_id: UUID, *, machine: str, title: str, description: str, approved_by: UUID
    ) -> None:
        """Only call this after a person has approved. Calling it twice creates one task."""
        async with self._session() as session:
            if await session.get(MaintenanceTask, task_id) is None:
                session.add(
                    MaintenanceTask(
                        id=task_id,
                        tenant_id=self._tenant_id,
                        machine_code=machine,
                        title=title,
                        description=description,
                        approved_by=approved_by,
                    )
                )
                await session.commit()

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[AsyncSession]:
        try:
            async with self._session_factory() as session:
                yield session
        except (SQLAlchemyError, OSError) as error:
            raise AppError(
                "The manufacturing data is not available right now.",
                code="data_unavailable",
                status_code=503,
            ) from error


async def _make_read_only(session: AsyncSession) -> None:
    """PostgreSQL then refuses changes, even if a prepared query contained a mistake."""
    if session.get_bind().dialect.name == "postgresql":
        await session.execute(text("SET TRANSACTION READ ONLY"))
        await session.execute(text(f"SET LOCAL statement_timeout = {QUERY_TIMEOUT_MS}"))
