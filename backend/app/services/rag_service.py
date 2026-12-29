"""Answers questions from the documents: retrieve, build the prompt, generate, check citations."""

import logging
from collections.abc import AsyncIterator

from app.ai.interfaces import ChatProvider
from app.core.exceptions import AppError
from app.core.request_context import request_id_var
from app.observability.metrics import ANSWERS, CITATION_COVERAGE
from app.rag.citations import Citation, measure_coverage, resolve_citations
from app.rag.prompt import INSUFFICIENT_EVIDENCE, build_prompt
from app.retrieval.pipeline import RetrievalPipeline, RetrievalResult
from app.retrieval.types import RetrievedChunk, SearchFilter
from app.schemas.chat import (
    ChatEvent,
    ChatRequest,
    ChatResponse,
    CitationResponse,
    DoneEvent,
    ErrorEvent,
    TokenEvent,
)
from app.schemas.error import ErrorDetail
from app.schemas.search import SearchDiagnostics, SearchHit, SearchRequest, SearchResponse

logger = logging.getLogger(__name__)


class RagService:
    def __init__(self, *, retrieval: RetrievalPipeline, chat: ChatProvider, tenant_id: str) -> None:
        self._retrieval = retrieval
        self._chat = chat
        self._tenant_id = tenant_id

    async def search(self, request: SearchRequest) -> SearchResponse:
        """Only retrieve, to see which sources an answer would be based on, and why."""
        result = await self._retrieve(request)
        return SearchResponse(
            results=[_to_search_hit(chunk) for chunk in result.chunks],
            diagnostics=SearchDiagnostics.model_validate(result.diagnostics),
        )

    async def answer(self, request: ChatRequest) -> ChatResponse:
        chunks = (await self._retrieve(request)).chunks
        if not chunks:
            return _no_evidence()
        answer = await self._chat.generate(build_prompt(request.question, chunks))
        return _to_response(answer, chunks)

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatEvent]:
        """Yield tokens and finish with exactly one DoneEvent or ErrorEvent."""
        try:
            chunks = (await self._retrieve(request)).chunks
            if not chunks:
                yield DoneEvent(response=_no_evidence())
                return
            pieces: list[str] = []
            async for text in self._chat.stream(build_prompt(request.question, chunks)):
                pieces.append(text)
                yield TokenEvent(text=text)
            yield DoneEvent(response=_to_response("".join(pieces), chunks))
        except AppError as error:
            yield _to_error_event(error.code, error.message)
        except Exception:
            # Status 200 is already sent, so the central exception handlers cannot help here.
            logger.exception("Streaming an answer failed")
            yield _to_error_event("internal_error", "An unexpected error occurred.")

    async def _retrieve(self, request: SearchRequest) -> RetrievalResult:
        filters = SearchFilter(
            tenant_id=self._tenant_id,
            document_ids=request.document_ids,
            file_types=[file_type.value for file_type in request.file_types],
        )
        result = await self._retrieval.retrieve(
            request.question, filters=filters, strategy=request.strategy, top_k=request.top_k
        )
        diagnostics = result.diagnostics
        # The question and the generated queries are not logged: they are user data.
        logger.log(
            logging.WARNING if diagnostics.warnings else logging.INFO,
            "Chunks retrieved",
            extra={
                "context": {
                    "strategy": diagnostics.strategy,
                    "candidates": diagnostics.candidate_count,
                    "scores": [round(chunk.final_score, 3) for chunk in result.chunks],
                    "milliseconds": {s.name: s.duration_ms for s in diagnostics.stages},
                    "warnings": diagnostics.warnings,
                }
            },
        )
        return result


def _no_evidence() -> ChatResponse:
    """Also used without calling the model: with no sources there is nothing to answer from."""
    ANSWERS.labels("no").inc()
    return ChatResponse(answer=INSUFFICIENT_EVIDENCE, grounded=False, citations=[])


def _to_response(answer: str, chunks: list[RetrievedChunk]) -> ChatResponse:
    cited = resolve_citations(answer, chunks)
    if not cited.citations:
        return _no_evidence()
    ANSWERS.labels("yes").inc()
    CITATION_COVERAGE.observe(measure_coverage(cited.text))
    return ChatResponse(
        answer=cited.text,
        grounded=True,
        citations=[_to_citation_response(citation) for citation in cited.citations],
    )


def _to_citation_response(citation: Citation) -> CitationResponse:
    chunk, record = citation.chunk, citation.chunk.record
    return CitationResponse(
        number=citation.number,
        document_id=record.document_id,
        file_name=record.file_name,
        location=record.location,
        chunk_index=record.chunk_index,
        score=round(chunk.final_score, 3),
        score_type=chunk.final_score_type,
        excerpt=chunk.evidence,
    )


def _to_search_hit(chunk: RetrievedChunk) -> SearchHit:
    record = chunk.record
    return SearchHit(
        document_id=record.document_id,
        file_name=record.file_name,
        location=record.location,
        chunk_index=record.chunk_index,
        scores={score_type: round(score, 4) for score_type, score in chunk.scores.items()},
        text=record.text,
        context=record.context,
        parent_text=chunk.parent_text,
        facts=list(chunk.facts),
    )


def _to_error_event(code: str, message: str) -> ErrorEvent:
    return ErrorEvent(
        error=ErrorDetail(code=code, message=message, request_id=request_id_var.get())
    )
