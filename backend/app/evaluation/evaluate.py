"""Evaluates the configured search and answers on the golden dataset.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.evaluation.evaluate --provider local

    --save            store the result in the application's database, for the analytics page and
                      Grafana
    --check           fail if a value is clearly worse than data/baseline.json (regression test)
    --write-baseline  make this result the new baseline

The search metrics need no API key. The answers are only evaluated if DEEPINFRA_API_KEY and
DEEPINFRA_MODEL are set: about 5 model calls per question.
"""

import argparse
import asyncio
import json
import logging
import statistics
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.ai.factory import create_embedding_provider
from app.config.settings import Settings, get_settings
from app.core.resources import Resources, create_resources
from app.evaluation.benchmark import (
    TENANT,
    BenchmarkQuestion,
    Dataset,
    Measurement,
    index_documents,
    load_dataset,
    measure,
)
from app.evaluation.judge import AnswerJudge, AnswerScores
from app.evaluation.metrics import precision_at_k, recall_at_k, reciprocal_rank
from app.models.evaluation_run import EvaluationRun
from app.observability.tracing import configure_tracing, get_trace_id, send_score, tracer
from app.rag.prompt import build_prompt
from app.retrieval.types import SearchFilter

BASELINE = Path(__file__).parent / "data" / "baseline.json"
# One of 30 questions changes a mean by up to 0.033. Smaller differences are noise.
TOLERANCE = 0.035


def summarize_search(measurements: list[Measurement]) -> dict[str, float]:
    pairs = [(item.found, item.question.relevant) for item in measurements]
    scores = {
        f"recall_at_{k}": statistics.fmean(
            recall_at_k(found, relevant, k) for found, relevant in pairs
        )
        for k in (1, 3, 5)
    }
    scores["precision_at_3"] = statistics.fmean(precision_at_k(f, r, 3) for f, r in pairs)
    scores["mrr"] = statistics.fmean(reciprocal_rank(f, r) for f, r in pairs)
    return scores


def find_regressions(
    scores: dict[str, float], baseline: dict[str, float], tolerance: float = TOLERANCE
) -> list[str]:
    """Compare only what was measured both times."""
    return [
        f"{name}: {scores[name]:.3f}, baseline {baseline[name]:.3f}"
        for name in sorted(scores.keys() & baseline.keys())
        if scores[name] < baseline[name] - tolerance
    ]


async def evaluate_answers(
    resources: Resources, judge: AnswerJudge, questions: list[BenchmarkQuestion]
) -> dict[str, float]:
    results = [await _evaluate_answer(resources, judge, question) for question in questions]
    return {
        name: statistics.fmean(asdict(result)[name] for result in results)
        for name in asdict(results[0])
    }


async def _evaluate_answer(
    resources: Resources, judge: AnswerJudge, question: BenchmarkQuestion
) -> AnswerScores:
    # One trace per question, so a bad value can be examined in Langfuse or Tempo.
    with tracer.start_as_current_span("evaluation.question"):
        result = await resources.retrieval.retrieve(
            question.question, filters=SearchFilter(tenant_id=TENANT)
        )
        if not result.chunks:
            return AnswerScores(0, 0, 0, 0)
        answer = await resources.chat.generate(build_prompt(question.question, result.chunks))
        scores = await judge.score(
            question.question, answer, result.chunks, expected=question.expected_answer
        )
        trace_id = get_trace_id()
        for name, value in asdict(scores).items():
            if trace_id:
                send_score(name, value, trace_id=trace_id, score_id=f"{trace_id}-{name}")
        return scores


async def run(provider: Literal["local", "deepinfra"], dataset: Dataset) -> EvaluationRun:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        settings = Settings(
            embedding_provider=provider,
            database_url=f"sqlite+aiosqlite:///{Path(folder).as_posix()}/evaluation.db",
            qdrant_url=":memory:",
        )
        # The dataset has no graph, and no minimum similarity was tuned for it.
        settings.graph.enabled = False
        settings.retrieval.dense_score_threshold = -1
        strategy = settings.retrieval.strategy
        can_answer = bool(settings.deepinfra_api_key and settings.deepinfra_model)
        configure_tracing(settings, "evaluation")
        resources = create_resources(settings)
        try:
            ids = await index_documents(resources, dataset)
            scores = summarize_search(await measure(resources, dataset, strategy, ids))
            if can_answer:
                judge = AnswerJudge(resources.chat, create_embedding_provider(settings))
                scores |= await evaluate_answers(resources, judge, dataset.questions)
        finally:
            await resources.close()
    return EvaluationRun(
        strategy=strategy,
        question_count=len(dataset.questions),
        embedding_model=settings.embedding_model,
        answer_model=settings.deepinfra_model if can_answer else None,
        scores={name: round(value, 4) for name, value in scores.items()},
    )


async def save(result: EvaluationRun) -> None:
    engine = create_async_engine(get_settings().sqlalchemy_url)
    try:
        async with AsyncSession(engine) as session:
            session.add(result)
            await session.commit()
    finally:
        await engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate search and answers.")
    parser.add_argument("--provider", choices=["local", "deepinfra"], default="local")
    parser.add_argument("--save", action="store_true")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--write-baseline", action="store_true")
    arguments = parser.parse_args()
    logging.disable(logging.ERROR)

    result = asyncio.run(run(arguments.provider, load_dataset()))
    # Saving ends the connection of the object to the database, so the values are read before.
    scores = dict(result.scores)
    print(f"{result.question_count} questions, {result.strategy}, {result.embedding_model}")
    for name, value in scores.items():
        print(f"{name:<22}{value:.3f}")
    if result.answer_model is None:
        print("Answers were not evaluated: DEEPINFRA_API_KEY and DEEPINFRA_MODEL are not set.")
    if arguments.save:
        asyncio.run(save(result))
        print("Saved.")
    if arguments.write_baseline:
        BASELINE.write_text(json.dumps(scores, indent=2) + "\n", encoding="utf-8")
    if arguments.check:
        regressions = find_regressions(scores, json.loads(BASELINE.read_text(encoding="utf-8")))
        print(
            "\n".join(["Worse than the baseline:", *regressions])
            if regressions
            else "No regression."
        )
        return 1 if regressions else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
