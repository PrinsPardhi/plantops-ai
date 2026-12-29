"""Connects Alembic to the application's database and models."""

import asyncio

from alembic import context
from sqlalchemy import Connection
from sqlalchemy.ext.asyncio import create_async_engine

from app.config.settings import get_settings

# Importing a model registers its table on Base. Import every new model here.
from app.models import (  # noqa: F401
    document,
    document_file,
    document_section,
    evaluation_run,
    feedback,
    manufacturing,
    user,
)
from app.models.base import Base


def run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        context.run_migrations()


async def connect_and_run() -> None:
    # Tests pass their own address through the config attributes.
    url = context.config.attributes.get("database_url") or get_settings().sqlalchemy_url
    engine = create_async_engine(url)
    async with engine.connect() as connection:
        await connection.run_sync(run_migrations)
    await engine.dispose()


asyncio.run(connect_and_run())
