"""Saves unfinished runs, so they survive a pause, an error or a restart.

LangGraph's asynchronous PostgreSQL saver does not work with the event loop that Python uses on
Windows. This class runs the synchronous one in threads instead, which works everywhere.
"""

import asyncio
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from contextlib import contextmanager
from threading import Lock
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    BaseCheckpointSaver,
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection, OperationalError
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool, PoolTimeout

from app.config.settings import Settings
from app.core.exceptions import AppError

# LangGraph manages its own tables. A separate schema keeps them away from our migrations.
SCHEMA = "langgraph"


class ThreadedPostgresSaver(PostgresSaver):
    def __init__(self, url: str) -> None:
        self._pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
            url,
            min_size=0,
            max_size=4,
            timeout=5,
            open=False,
            kwargs={
                "autocommit": True,
                "prepare_threshold": 0,
                "row_factory": dict_row,
                "options": f"-c search_path={SCHEMA}",
                "connect_timeout": 5,
            },
        )
        super().__init__(self._pool)
        self._setup_lock = Lock()
        self._is_ready = False

    async def aget_tuple(self, config: RunnableConfig) -> CheckpointTuple | None:
        return await self._run(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        def load() -> list[CheckpointTuple]:
            return list(self.list(config, filter=filter, before=before, limit=limit))

        for item in await self._run(load):
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await self._run(self.put, config, checkpoint, metadata, new_versions)

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await self._run(self.put_writes, config, writes, task_id, task_path)

    async def adelete_thread(self, thread_id: str) -> None:
        await self._run(self.delete_thread, thread_id)

    async def close(self) -> None:
        await asyncio.to_thread(self._pool.close)

    async def _run[Result](self, function: Callable[..., Result], *arguments: object) -> Result:
        def call() -> Result:
            with _translate_errors():
                self._prepare()
                return function(*arguments)

        return await asyncio.to_thread(call)

    def _prepare(self) -> None:
        """Connect and create the tables on first use, so the API also starts without them."""
        with self._setup_lock:
            if self._is_ready:
                return
            self._pool.open()
            with self._pool.connection() as connection:
                connection.execute(f"CREATE SCHEMA IF NOT EXISTS {SCHEMA}")
            self.setup()
            self._is_ready = True


def create_checkpointer(settings: Settings) -> BaseCheckpointSaver[str]:
    url = settings.sqlalchemy_url
    if not url.startswith("postgresql"):
        # Tests use SQLite. Their runs do not have to survive a restart.
        return InMemorySaver()
    return ThreadedPostgresSaver(url.replace("+asyncpg", "", 1))


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except (OperationalError, PoolTimeout) as error:
        raise AppError(
            "The database is not available right now.",
            code="database_unavailable",
            status_code=503,
        ) from error
