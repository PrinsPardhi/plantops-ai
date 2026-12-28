"""Shows questions that need relations, and compares text search with GraphRAG.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.evaluation.graph_demo

Needs a running Neo4j. Indexing, search and all database queries are real. By default only the
replies of the language model are replaced by prepared ones, so no API key is needed.
``--live`` lets the configured model extract the facts instead.
"""

import argparse
import asyncio
import json
import logging
import tempfile
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.ai.interfaces import ChatProvider, Prompt
from app.config.retrieval import RetrievalStrategy
from app.config.settings import PROJECT_ROOT, Settings
from app.core.resources import Resources, create_resources
from app.models.base import Base
from app.models.document import Document
from app.retrieval.types import SearchFilter
from app.services.document_service import DocumentService

SAMPLE_DATA = PROJECT_ROOT / "sample-data"
EXTRACTIONS = Path(__file__).parent / "data" / "graph_extractions.json"
TOP_K = 5


@dataclass(frozen=True)
class DemoQuestion:
    question: str
    # Without one of these documents the question cannot be answered completely.
    required: frozenset[str]


QUESTIONS = [
    DemoQuestion(
        "Which other machines contain the component that caused incident INC-2026-0140?",
        frozenset({"Maintenance record MR-2026-0911.txt", "Component register.txt"}),
    ),
    DemoQuestion(
        "Which machines experienced cooling failures, and what common component caused them?",
        frozenset({"Machine overheating incident report.pdf", "Incident INC-2026-0093.txt"}),
    ),
]


class PreparedExtractions:
    """Implements ChatProvider with replies that a person wrote for the sample documents."""

    def __init__(self) -> None:
        self._replies = json.loads(EXTRACTIONS.read_text(encoding="utf-8"))

    async def generate(self, prompt: Prompt) -> str:
        for reply in self._replies:
            if reply["marker"] in prompt.user:
                return json.dumps(reply)
        return '{"entities": [], "relations": []}'

    async def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        yield await self.generate(prompt)


async def index_sample_data(resources: Resources, tenant_id: str) -> list[Document]:
    async with resources.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    documents = []
    async with resources.session_factory() as session:
        service = DocumentService(
            session,
            tenant_id=tenant_id,
            search_index=resources.search_index,
            graph=resources.graph,
            max_upload_bytes=10_000_000,
        )
        for path in sorted(SAMPLE_DATA.iterdir()):
            content = path.read_bytes()
            document = await service.register_upload(path.name, content)
            await resources.ingestion.run(document.id, content)
            await session.refresh(document)
            documents.append(document)
    return documents


async def main(*, live: bool) -> None:
    logging.disable(logging.ERROR)
    # A tenant of its own, so the demo never mixes with your documents.
    tenant_id = f"demo-{uuid4()}"
    chat: ChatProvider | None = None if live else PreparedExtractions()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings(
            embedding_provider="local",
            database_url=f"sqlite+aiosqlite:///{Path(folder).as_posix()}/demo.db",
            qdrant_url=":memory:",
        )
        settings.graph.enabled = True
        settings.retrieval.dense_score_threshold = -1
        resources = create_resources(settings, chat=chat)
        documents: list[Document] = []
        try:
            documents = await index_sample_data(resources, tenant_id)
            for document in documents:
                print(f"{document.graph_fact_count} facts, {document.graph_status}", end=" ")
                print(document.file_name, document.graph_error or "")
            for item in QUESTIONS:
                await _compare(resources, tenant_id, item)
        finally:
            if resources.graph:
                for document in documents:
                    await resources.graph.delete_document(tenant_id, document.id)
            await resources.close()


async def _compare(resources: Resources, tenant_id: str, item: DemoQuestion) -> None:
    print(f"\n{item.question}")
    for strategy in (RetrievalStrategy.HYBRID_RERANK, RetrievalStrategy.GRAPH):
        result = await resources.retrieval.retrieve(
            item.question,
            filters=SearchFilter(tenant_id=tenant_id),
            strategy=strategy,
            top_k=TOP_K,
        )
        files = list(dict.fromkeys(chunk.record.file_name for chunk in result.chunks))
        missing = sorted(item.required - set(files))
        print(f"  {strategy}: {'missing ' + ', '.join(missing) if missing else 'complete'}")
        for position, chunk in enumerate(result.chunks, start=1):
            facts = f" | {'; '.join(chunk.facts)}" if chunk.facts else ""
            print(f"    {position}. {chunk.record.file_name}{facts}")
        for warning in result.diagnostics.warnings:
            print(f"    warning: {warning}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare text search with GraphRAG.")
    parser.add_argument("--live", action="store_true", help="Extract facts with the real model")
    asyncio.run(main(live=parser.parse_args().live))
