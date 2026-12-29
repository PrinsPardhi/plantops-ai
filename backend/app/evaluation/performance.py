"""Measures how fast documents are processed and searched, also with many users at once.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.evaluation.performance

It uses the real PostgreSQL and Qdrant with a tenant and collections of its own, which it removes at
the end. The embeddings run on this machine. The language model is not part of it: its time depends
on the provider, and the dashboard "AI performance" shows it for real questions.
"""

import argparse
import asyncio
import logging
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from uuid import uuid4

from sqlalchemy import delete, select

from app.config.retrieval import RetrievalStrategy
from app.config.settings import Settings
from app.core.resources import Resources, create_resources
from app.evaluation.benchmark import Dataset, load_dataset
from app.models.document import Document, DocumentStatus
from app.repositories.document_repository import DocumentRepository
from app.retrieval.types import SearchFilter
from app.services.document_service import DocumentService

STRATEGIES = (RetrievalStrategy.SPARSE, RetrievalStrategy.HYBRID, RetrievalStrategy.HYBRID_RERANK)
CONCURRENT_USERS = (1, 5, 20)


@dataclass(frozen=True)
class Load:
    durations_ms: list[float]
    seconds: float

    def percentile(self, share: float) -> float:
        ordered = sorted(self.durations_ms)
        return ordered[math.ceil(share * len(ordered)) - 1]


async def run_load(work: Callable[[int], Awaitable[object]], *, count: int, users: int) -> Load:
    """Call ``work`` ``count`` times. Each user sends the next request after the previous one."""
    durations = []
    numbers = iter(range(count))

    async def act_as_user() -> None:
        for number in numbers:
            started_at = time.perf_counter()
            await work(number)
            durations.append((time.perf_counter() - started_at) * 1000)

    started_at = time.perf_counter()
    async with asyncio.TaskGroup() as group:
        for _ in range(users):
            group.create_task(act_as_user())
    return Load(durations, time.perf_counter() - started_at)


async def process_documents(
    resources: Resources, dataset: Dataset, tenant_id: str, copies: int
) -> float:
    """Return the seconds for all documents, one after the other like in one worker."""
    ids = []
    async with resources.session_factory() as session:
        service = DocumentService(
            session,
            tenant_id=tenant_id,
            search_index=resources.search_index,
            graph=None,
            max_upload_bytes=1_000_000,
        )
        for copy in range(copies):
            for item in dataset.documents:
                # A different name and text each time, otherwise it would be the same document.
                content = f"{item.text}\n\nCopy {copy}".encode()
                document = await service.register_upload(f"{copy}-{item.file_name}", content)
                ids.append(document.id)
    started_at = time.perf_counter()
    for document_id in ids:
        await resources.jobs.process_document(document_id)
    seconds = time.perf_counter() - started_at

    async with resources.session_factory() as session:
        query = select(Document.status).where(Document.tenant_id == tenant_id)
        if set(await session.scalars(query)) != {DocumentStatus.READY}:
            raise RuntimeError("Not every document was processed.")
    return seconds


async def measure(resources: Resources, tenant_id: str, *, copies: int, count: int) -> None:
    dataset = load_dataset()
    # Loads the embedding model, which happens only once in a real worker as well.
    await process_documents(resources, dataset, tenant_id, copies=1)
    await _clean_up(resources, tenant_id)
    seconds = await process_documents(resources, dataset, tenant_id, copies)
    total = len(dataset.documents) * copies
    print(
        f"{total} short documents processed in {seconds:.1f} s: {total / seconds:.1f} per second\n"
    )

    questions = [question.question for question in dataset.questions]
    filters = SearchFilter(tenant_id=tenant_id)

    print("| Work | Users at once | Median ms | P95 ms | Per second |")
    print("| --- | --- | --- | --- | --- |")

    async def list_documents(_: int) -> None:
        async with resources.session_factory() as session:
            await DocumentRepository(session, tenant_id).list_page(limit=100, offset=0)

    for users in CONCURRENT_USERS:
        _print(
            f"List {total} documents",
            users,
            await run_load(list_documents, count=count, users=users),
        )

    for strategy in STRATEGIES:

        async def search(number: int, strategy: RetrievalStrategy = strategy) -> None:
            question = questions[number % len(questions)]
            result = await resources.retrieval.retrieve(
                question, filters=filters, strategy=strategy
            )
            if result.diagnostics.warnings:
                # A search that skipped a step would look faster than it is.
                raise RuntimeError(str(result.diagnostics.warnings))

        await search(0)  # Loads the models.
        for users in CONCURRENT_USERS:
            _print(f"Search: {strategy}", users, await run_load(search, count=count, users=users))


def _print(name: str, users: int, load: Load) -> None:
    rate = len(load.durations_ms) / load.seconds
    print(
        f"| {name} | {users} | {load.percentile(0.5):.0f} | {load.percentile(0.95):.0f} "
        f"| {rate:.1f} |"
    )


async def _clean_up(resources: Resources, tenant_id: str) -> None:
    async with resources.session_factory() as session:
        # The database deletes files and sections together with their document.
        await session.execute(delete(Document).where(Document.tenant_id == tenant_id))
        await session.commit()


async def main(copies: int, count: int) -> None:
    logging.disable(logging.ERROR)
    name = f"performance-{uuid4().hex[:8]}"
    settings = Settings(embedding_provider="local", qdrant_collection=name)
    # Building the graph is work for the language model.
    settings.graph.enabled = False
    resources = create_resources(settings)
    try:
        await measure(resources, name, copies=copies, count=count)
    finally:
        await _clean_up(resources, name)
        for collection in (await resources.qdrant.get_collections()).collections:
            if collection.name.startswith(name):
                await resources.qdrant.delete_collection(collection.name)
        await resources.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Measure processing and searching.")
    parser.add_argument("--copies", type=int, default=4, help="Copies of the 26 test documents")
    parser.add_argument("--requests", type=int, default=100, help="Requests per measurement")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.copies, arguments.requests))
