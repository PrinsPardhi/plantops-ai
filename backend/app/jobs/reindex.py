"""Processes all documents again, from the original files in PostgreSQL.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.jobs.reindex

Needed after restoring a backup, because Qdrant and Neo4j are rebuilt instead of saved, and after
changing the embedding model or the chunk size. A running worker does the work. Each document can be
searched again as soon as it is ready. With the knowledge graph, this causes model calls.
"""

import argparse
import asyncio
from collections.abc import Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.config.settings import Settings, get_settings
from app.jobs.queue import PROCESS_DOCUMENT, create_celery
from app.repositories.document_repository import mark_for_processing


async def reindex(settings: Settings, tenant_id: str | None, send: Callable[[UUID], object]) -> int:
    """Return the number of documents. All tenants, unless one is given."""
    engine = create_async_engine(settings.sqlalchemy_url)
    try:
        async with AsyncSession(engine) as session:
            document_ids = await mark_for_processing(session, tenant_id)
    finally:
        await engine.dispose()
    # If this stops halfway, a starting worker finds the remaining ones later as lost jobs.
    for document_id in document_ids:
        send(document_id)
    return len(document_ids)


def main() -> None:
    parser = argparse.ArgumentParser(description="Process all documents again.")
    parser.add_argument("--tenant", help="Only this tenant")
    arguments = parser.parse_args()
    settings = get_settings()
    if settings.queue.mode != "celery":
        raise SystemExit("This needs a worker: set PLANTOPS_QUEUE__MODE=celery.")
    celery = create_celery(settings)

    def send(document_id: UUID) -> object:
        return celery.send_task(PROCESS_DOCUMENT, args=[str(document_id)])

    count = asyncio.run(reindex(settings, arguments.tenant, send))
    print(f"{count} documents are waiting for the worker.")


if __name__ == "__main__":
    main()
