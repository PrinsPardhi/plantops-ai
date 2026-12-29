"""Connects the retrieval techniques.

    question -> plan -> dense + sparse search -> RRF -> rerank -> graph -> parent context

The strategy decides which steps run. If an optional step fails, the pipeline continues
without it and adds a warning, because a slightly worse result is better than none.
"""

import asyncio
import time
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from itertools import zip_longest
from uuid import UUID

from app.config.retrieval import RetrievalSettings, RetrievalStrategy
from app.core.exceptions import AppError
from app.graph.retriever import GraphRetriever
from app.observability.metrics import (
    RETRIEVAL_DURATION,
    RETRIEVAL_STAGE_DURATION,
    RETRIEVALS,
)
from app.observability.tracing import mark_failed, tracer
from app.retrieval.fusion import reciprocal_rank_fusion
from app.retrieval.parent_context import ParentContextLoader, keep_best_chunk_per_parent
from app.retrieval.query_planning import (
    QueryPlan,
    QueryPlanner,
    QuestionType,
    SearchTask,
    plan_without_model,
)
from app.retrieval.types import Reranker, RetrievedChunk, Retriever, ScoreType, SearchFilter


@dataclass(frozen=True)
class Techniques:
    """The steps that a strategy uses."""

    dense: bool = False
    sparse: bool = False
    rerank: bool = False
    multi_query: bool = False
    decomposition: bool = False
    graph: bool = False
    parent_context: bool = False


def select_techniques(strategy: RetrievalStrategy, settings: RetrievalSettings) -> Techniques:
    match strategy:
        case RetrievalStrategy.DENSE:
            return Techniques(dense=True)
        case RetrievalStrategy.SPARSE:
            return Techniques(sparse=True)
        case RetrievalStrategy.HYBRID:
            return Techniques(dense=True, sparse=True)
        case RetrievalStrategy.HYBRID_RERANK:
            return Techniques(dense=True, sparse=True, rerank=settings.rerank_enabled)
        case RetrievalStrategy.GRAPH:
            # The graph returns whole sections, so the text results are expanded as well.
            return Techniques(
                dense=True,
                sparse=True,
                rerank=settings.rerank_enabled,
                graph=True,
                parent_context=True,
            )
        case RetrievalStrategy.ADVANCED:
            return Techniques(
                dense=True,
                sparse=True,
                rerank=settings.rerank_enabled,
                multi_query=settings.multi_query_enabled,
                decomposition=settings.decomposition_enabled,
                graph=True,
                parent_context=settings.parent_context_enabled,
            )


@dataclass(frozen=True)
class Stage:
    name: str
    duration_ms: float


@dataclass
class Diagnostics:
    """Explains how a result came about."""

    strategy: RetrievalStrategy
    question_type: QuestionType = QuestionType.SIMPLE
    queries: list[str] = field(default_factory=list)
    candidate_count: int = 0
    graph_section_count: int = 0
    stages: list[Stage] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @contextmanager
    def measure(self, name: str) -> Iterator[None]:
        started_at = time.perf_counter()
        with tracer.start_as_current_span(
            f"retrieval.{name}", record_exception=False, set_status_on_exception=False
        ):
            try:
                yield
            except AppError as error:
                mark_failed(error)
                raise
            finally:
                duration = time.perf_counter() - started_at
                RETRIEVAL_STAGE_DURATION.labels(name).observe(duration)
                self.stages.append(Stage(name, round(duration * 1000, 1)))


@dataclass(frozen=True)
class RetrievalResult:
    chunks: list[RetrievedChunk]
    diagnostics: Diagnostics


class RetrievalPipeline:
    def __init__(
        self,
        *,
        dense: Retriever,
        sparse: Retriever,
        planner: QueryPlanner,
        reranker: Reranker,
        parent_context: ParentContextLoader,
        graph: GraphRetriever | None,
        settings: RetrievalSettings,
    ) -> None:
        self._dense = dense
        self._sparse = sparse
        self._planner = planner
        self._reranker = reranker
        self._parent_context = parent_context
        self._graph = graph
        self._settings = settings

    async def retrieve(
        self,
        question: str,
        *,
        filters: SearchFilter,
        strategy: RetrievalStrategy | None = None,
        top_k: int | None = None,
    ) -> RetrievalResult:
        """Return the best chunks. ``strategy`` and ``top_k`` default to the settings."""
        strategy = strategy or self._settings.strategy
        started_at = time.perf_counter()
        outcome = "failed"
        with tracer.start_as_current_span(
            "retrieval",
            attributes={
                "plantops.retrieval.strategy": strategy,
                "langfuse.observation.type": "retriever",
            },
            record_exception=False,
            set_status_on_exception=False,
        ) as span:
            try:
                result = await self._run(question, filters, strategy, top_k)
                outcome = "found" if result.chunks else "empty"
                # Neither the question nor the texts: they are user data.
                span.set_attribute("plantops.retrieval.results", len(result.chunks))
                span.set_attribute("plantops.retrieval.warnings", result.diagnostics.warnings)
                return result
            except AppError as error:
                mark_failed(error)
                raise
            finally:
                RETRIEVALS.labels(strategy, outcome).inc()
                RETRIEVAL_DURATION.labels(strategy).observe(time.perf_counter() - started_at)

    async def _run(
        self,
        question: str,
        filters: SearchFilter,
        strategy: RetrievalStrategy,
        top_k: int | None,
    ) -> RetrievalResult:
        techniques = select_techniques(strategy, self._settings)
        diagnostics = Diagnostics(strategy)

        plan = await self._plan(question, techniques, diagnostics)
        # From here on there is one list of chunks per search task.
        rankings = await self._search(plan.tasks, techniques, filters, diagnostics)
        if techniques.rerank:
            rankings = await self._rerank(plan.tasks, rankings, diagnostics)

        chunks = _take_turns(rankings)
        if techniques.graph:
            chunks = await self._add_graph_results(question, chunks, filters, diagnostics)
        if techniques.parent_context:
            chunks = keep_best_chunk_per_parent(chunks)
        chunks = chunks[: top_k or self._settings.final_top_k]
        if techniques.parent_context and chunks:
            with diagnostics.measure("parent_context"):
                chunks = await self._parent_context.load(chunks)
        return RetrievalResult(chunks, diagnostics)

    async def _plan(
        self, question: str, techniques: Techniques, diagnostics: Diagnostics
    ) -> QueryPlan:
        plan = plan_without_model(question)
        if techniques.multi_query or techniques.decomposition:
            try:
                with diagnostics.measure("query_planning"):
                    plan = await self._planner.plan(
                        question,
                        max_rewrites=(
                            self._settings.multi_query_count if techniques.multi_query else 0
                        ),
                        max_questions=(
                            self._settings.decomposition_max_questions
                            if techniques.decomposition
                            else 0
                        ),
                    )
            except AppError as error:
                diagnostics.warnings.append(
                    f"Only the original question was searched. {error.message}"
                )
        diagnostics.question_type = plan.question_type
        diagnostics.queries = plan.queries
        return plan

    async def _search(
        self,
        tasks: list[SearchTask],
        techniques: Techniques,
        filters: SearchFilter,
        diagnostics: Diagnostics,
    ) -> list[list[RetrievedChunk]]:
        """Run every query in every selected index at the same time, then fuse per task."""
        retrievers: list[tuple[Retriever, int]] = []
        if techniques.dense:
            retrievers.append((self._dense, self._settings.dense_top_k))
        if techniques.sparse:
            retrievers.append((self._sparse, self._settings.sparse_top_k))

        searches = [
            (task_number, retriever.name, retriever.retrieve(query, limit=limit, filters=filters))
            for task_number, task in enumerate(tasks)
            for query in task.queries
            for retriever, limit in retrievers
        ]
        with diagnostics.measure("search"):
            outcomes = await asyncio.gather(
                *(search for _, _, search in searches), return_exceptions=True
            )

        results: list[list[list[RetrievedChunk]]] = [[] for _ in tasks]
        failures: dict[str, AppError] = {}
        for (task_number, name, _), outcome in zip(searches, outcomes, strict=True):
            if isinstance(outcome, AppError):
                failures[name] = outcome
            elif isinstance(outcome, BaseException):
                raise outcome
            else:
                results[task_number].append(outcome)
        if failures and len(failures) == len(retrievers):
            raise next(iter(failures.values()))
        diagnostics.warnings += [
            f"The {name} search failed. {error.message}" for name, error in failures.items()
        ]

        rankings = [self._fuse(task_results) for task_results in results]
        diagnostics.candidate_count = len(
            {chunk.record.id for ranking in rankings for chunk in ranking}
        )
        return rankings

    def _fuse(self, results: list[list[RetrievedChunk]]) -> list[RetrievedChunk]:
        if len(results) == 1:
            # Nothing to merge, so the original scores stay visible.
            return results[0]
        merged: dict[UUID, RetrievedChunk] = {}
        for chunk in (chunk for result in results for chunk in result):
            known = merged.get(chunk.record.id)
            merged[chunk.record.id] = (
                RetrievedChunk(chunk.record, _best_scores(known.scores, chunk.scores))
                if known
                else chunk
            )
        fused = reciprocal_rank_fusion(
            ([chunk.record.id for chunk in result] for result in results), k=self._settings.rrf_k
        )
        return [merged[chunk_id].with_score(ScoreType.FUSION, score) for chunk_id, score in fused]

    async def _rerank(
        self,
        tasks: list[SearchTask],
        rankings: list[list[RetrievedChunk]],
        diagnostics: Diagnostics,
    ) -> list[list[RetrievedChunk]]:
        reranked = []
        try:
            with diagnostics.measure("rerank"):
                for task, ranking in zip(tasks, rankings, strict=True):
                    candidates = ranking[: self._settings.candidate_count]
                    reranked.append(await self._rerank_one(task.question, candidates))
        except AppError as error:
            diagnostics.warnings.append(f"Results were not reranked. {error.message}")
            return rankings
        return reranked

    async def _rerank_one(
        self, question: str, candidates: list[RetrievedChunk]
    ) -> list[RetrievedChunk]:
        if not candidates:
            return []
        scores = await self._reranker.score(
            question, [chunk.record.search_text for chunk in candidates]
        )
        scored = [
            chunk.with_score(ScoreType.RERANK, score)
            for chunk, score in zip(candidates, scores, strict=True)
        ]
        minimum = self._settings.reranker_min_score
        if minimum is not None:
            scored = [chunk for chunk in scored if chunk.final_score >= minimum]
        return sorted(scored, key=lambda chunk: chunk.final_score, reverse=True)

    async def _add_graph_results(
        self,
        question: str,
        chunks: list[RetrievedChunk],
        filters: SearchFilter,
        diagnostics: Diagnostics,
    ) -> list[RetrievedChunk]:
        """Text and graph results take turns.

        They are not reranked together: a section that matters because of a relation often
        does not resemble the question, so the cross-encoder would drop exactly that one.
        """
        if self._graph is None:
            # "advanced" uses whatever is available, but "graph" makes no sense without it.
            if diagnostics.strategy is RetrievalStrategy.GRAPH:
                diagnostics.warnings.append("The knowledge graph is switched off.")
            return chunks
        try:
            with diagnostics.measure("graph"):
                found = await self._graph.retrieve(question, chunks, filters=filters)
        except AppError as error:
            diagnostics.warnings.append(f"The graph was not searched. {error.message}")
            return chunks
        diagnostics.graph_section_count = len(found)
        return _take_turns([chunks, found])


def _best_scores(
    first: dict[ScoreType, float], second: dict[ScoreType, float]
) -> dict[ScoreType, float]:
    """Several queries can find the same chunk. Keep its best score of each type."""
    return {
        score_type: max(scores[score_type] for scores in (first, second) if score_type in scores)
        for score_type in first | second
    }


def _take_turns(rankings: Sequence[list[RetrievedChunk]]) -> list[RetrievedChunk]:
    """Merge the tasks: the best chunk of each, then the second best of each, and so on.

    Sorting by score instead could fill all places with evidence for one part of a complex
    question. Duplicates are dropped.
    """
    if len(rankings) == 1:
        return rankings[0]
    chosen: dict[UUID, RetrievedChunk] = {}
    for row in zip_longest(*rankings):
        for chunk in row:
            if chunk is not None:
                chosen.setdefault(chunk.record.id, chunk)
    return list(chosen.values())
