"""Compares the retrieval strategies on a fixed set of questions.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.evaluation.benchmark

Uses the real ingestion and retrieval code with a temporary database and an in-memory
Qdrant, so it never touches your documents. By default the embeddings run on this machine and
no API key is needed. ``--provider deepinfra`` uses your DeepInfra settings instead.
"""

import argparse
import asyncio
import json
import logging
import statistics
import tempfile
import time
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import BaseModel

from app.config.retrieval import RetrievalStrategy
from app.config.settings import Settings
from app.core.resources import Resources, create_resources
from app.evaluation.metrics import precision_at_k, recall_at_k, reciprocal_rank
from app.models.base import Base
from app.models.document import Document, DocumentStatus
from app.retrieval.types import SearchFilter
from app.services.document_service import DocumentService

DATASET = Path(__file__).parent / "data" / "manufacturing.json"
K_VALUES = (1, 3, 5)
TENANT = "benchmark"
# Enough chunks to fill 5 places with different documents.
CHUNKS_PER_QUESTION = 20
QUESTION_TYPES = ("code", "wording", "multiple")


class BenchmarkDocument(BaseModel):
    id: str
    file_name: str
    text: str


class BenchmarkQuestion(BaseModel):
    question: str
    # code: contains an exact identifier. wording: uses other words than the document.
    # multiple: needs more than one document.
    type: Literal["code", "wording", "multiple"]
    relevant: list[str]
    # Written by hand from the documents. Used to judge answers in evaluate.py.
    expected_answer: str


class Dataset(BaseModel):
    documents: list[BenchmarkDocument]
    questions: list[BenchmarkQuestion]


@dataclass(frozen=True)
class Measurement:
    question: BenchmarkQuestion
    found: list[str]
    duration_ms: float


def load_dataset() -> Dataset:
    return Dataset.model_validate_json(DATASET.read_text(encoding="utf-8"))


async def index_documents(resources: Resources, dataset: Dataset) -> dict[str, str]:
    """Process the documents like real uploads. Maps database IDs to benchmark IDs."""
    async with resources.engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    benchmark_ids = {}
    async with resources.session_factory() as session:
        service = DocumentService(
            session,
            tenant_id=TENANT,
            search_index=resources.search_index,
            graph=None,
            max_upload_bytes=1_000_000,
        )
        for item in dataset.documents:
            content = item.text.encode()
            document = await service.register_upload(item.file_name, content)
            await resources.jobs.process_document(document.id)
            benchmark_ids[str(document.id)] = item.id
    async with resources.session_factory() as session:
        for document_id in benchmark_ids:
            document = await session.get_one(Document, UUID(document_id))
            if document.status != DocumentStatus.READY:
                raise RuntimeError(f"{document.file_name}: {document.error_message}")
    return benchmark_ids


async def measure(
    resources: Resources,
    dataset: Dataset,
    strategy: RetrievalStrategy,
    benchmark_ids: dict[str, str],
) -> list[Measurement]:
    filters = SearchFilter(tenant_id=TENANT)
    # Loads the models first, so the first question is not measured as extremely slow.
    await resources.retrieval.retrieve("warm up", filters=filters, strategy=strategy)

    measurements = []
    for question in dataset.questions:
        started_at = time.perf_counter()
        result = await resources.retrieval.retrieve(
            question.question, filters=filters, strategy=strategy, top_k=CHUNKS_PER_QUESTION
        )
        duration = (time.perf_counter() - started_at) * 1000
        if result.diagnostics.warnings:
            # A strategy that silently skipped a step would be measured under a wrong name.
            raise RuntimeError(f"{strategy}: {result.diagnostics.warnings}")
        found = [benchmark_ids[str(chunk.record.document_id)] for chunk in result.chunks]
        measurements.append(Measurement(question, list(dict.fromkeys(found)), duration))
    return measurements


def print_report(results: dict[RetrievalStrategy, list[Measurement]]) -> None:
    columns = [f"Recall@{k}" for k in K_VALUES] + [f"Precision@{k}" for k in K_VALUES]
    _print_row(["Strategy", *columns, "MRR", "Median ms", "Slowest ms"])
    _print_row(["---"] * (len(columns) + 4))
    for strategy, items in results.items():
        durations = [item.duration_ms for item in items]
        _print_row(
            [
                strategy,
                *(f"{_mean_recall(items, k):.3f}" for k in K_VALUES),
                *(
                    f"{_mean(precision_at_k(i.found, i.question.relevant, k) for i in items):.3f}"
                    for k in K_VALUES
                ),
                f"{_mean(reciprocal_rank(i.found, i.question.relevant) for i in items):.3f}",
                f"{statistics.median(durations):.0f}",
                f"{max(durations):.0f}",
            ]
        )

    print("\nRecall@3 per question type:\n")
    _print_row(["Strategy", *QUESTION_TYPES])
    _print_row(["---"] * (len(QUESTION_TYPES) + 1))
    for strategy, items in results.items():
        by_type = [[i for i in items if i.question.type == name] for name in QUESTION_TYPES]
        _print_row([strategy, *(f"{_mean_recall(group, 3):.3f}" for group in by_type)])


async def main(provider: Literal["local", "deepinfra"], details: Path | None) -> None:
    logging.disable(logging.ERROR)
    dataset = load_dataset()
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings(
            embedding_provider=provider,
            database_url=f"sqlite+aiosqlite:///{Path(folder).as_posix()}/benchmark.db",
            qdrant_url=":memory:",
        )
        # Measures the order of the results. A minimum similarity would need its own tuning.
        settings.retrieval.dense_score_threshold = -1
        settings.retrieval.reranker_min_score = None
        # The dataset has no graph: extracting one needs a language model.
        settings.graph.enabled = False
        resources = create_resources(settings)
        try:
            benchmark_ids = await index_documents(resources, dataset)
            results = {
                strategy: await measure(resources, dataset, strategy, benchmark_ids)
                for strategy in _choose_strategies(settings)
            }
        finally:
            await resources.close()

    print(f"{len(dataset.documents)} documents, {len(dataset.questions)} questions")
    print(f"Embeddings: {settings.embedding_model}")
    print(f"Reranker: {settings.retrieval.reranker_model}\n")
    print_report(results)
    if RetrievalStrategy.ADVANCED not in results:
        print("\nadvanced was not measured: planning needs DEEPINFRA_API_KEY and DEEPINFRA_MODEL.")
    if details:
        _save_details(details, results)


def _mean(values: Iterable[float]) -> float:
    return statistics.fmean(values)


def _mean_recall(items: list[Measurement], k: int) -> float:
    return _mean(recall_at_k(item.found, item.question.relevant, k) for item in items)


def _print_row(cells: list[str]) -> None:
    print(f"| {' | '.join(cells)} |")


def _choose_strategies(settings: Settings) -> list[RetrievalStrategy]:
    skipped = {RetrievalStrategy.GRAPH}
    if not (settings.deepinfra_api_key and settings.deepinfra_model):
        skipped.add(RetrievalStrategy.ADVANCED)
    return [strategy for strategy in RetrievalStrategy if strategy not in skipped]


def _save_details(path: Path, results: dict[RetrievalStrategy, list[Measurement]]) -> None:
    """Write the first documents per question, to see where a strategy fails."""
    rows = [
        {
            "strategy": strategy,
            "question": item.question.question,
            "relevant": item.question.relevant,
            "found": item.found[: max(K_VALUES)],
        }
        for strategy, items in results.items()
        for item in items
    ]
    path.write_text(json.dumps(rows, indent=2), encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Compare the retrieval strategies.")
    parser.add_argument("--provider", choices=["local", "deepinfra"], default="local")
    parser.add_argument("--details", type=Path, help="Write the found documents to a JSON file")
    arguments = parser.parse_args()
    asyncio.run(main(arguments.provider, arguments.details))
