"""Answers questions from the documents: retrieve, build the prompt, generate, check citations."""

import logging
from collections.abc import AsyncIterator

from app.ai.interfaces import ChatProvider
from app.core.exceptions import AppError
from app.core.request_context import request_id_var
from app.rag.citations import Citation, resolve_citations
from app.rag.prompt import INSUFFICIENT_EVIDENCE, build_prompt
from app.retrieval.retriever import Retriever
from app.retrieval.vector_store import RetrievedChunk, SearchFilter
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

logger = logging.getLogger(__name__)


class RagService:
    def __init__(self, *, retriever: Retriever, chat: ChatProvider) -> None:
        self._retriever = retriever
        self._chat = chat

    async def answer(self, request: ChatRequest) -> ChatResponse:
        chunks = await self._retrieve(request)
        if not chunks:
            return _no_evidence()
        answer = await self._chat.generate(build_prompt(request.question, chunks))
        return _to_response(answer, chunks)

    async def stream(self, request: ChatRequest) -> AsyncIterator[ChatEvent]:
        """Yield tokens and finish with exactly one DoneEvent or ErrorEvent."""
        try:
            chunks = await self._retrieve(request)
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

    async def _retrieve(self, request: ChatRequest) -> list[RetrievedChunk]:
        filters = SearchFilter(
            document_ids=request.document_ids,
            file_types=[file_type.value for file_type in request.file_types],
        )
        chunks = await self._retriever.retrieve(
            request.question, filters=filters, top_k=request.top_k
        )
        # Scores help to tune the threshold. The question is not logged: it is user data.
        logger.info(
            "Chunks retrieved",
            extra={"context": {"scores": [round(chunk.score, 3) for chunk in chunks]}},
        )
        return chunks


def _no_evidence() -> ChatResponse:
    """Used without calling the model: with no sources there is nothing to answer from."""
    return ChatResponse(answer=INSUFFICIENT_EVIDENCE, grounded=False, citations=[])


def _to_response(answer: str, chunks: list[RetrievedChunk]) -> ChatResponse:
    cited = resolve_citations(answer, chunks)
    return ChatResponse(
        answer=cited.text,
        grounded=bool(cited.citations),
        citations=[_to_citation_response(citation) for citation in cited.citations],
    )


def _to_citation_response(citation: Citation) -> CitationResponse:
    chunk = citation.chunk
    return CitationResponse(
        number=citation.number,
        document_id=chunk.document_id,
        file_name=chunk.file_name,
        location=chunk.location,
        chunk_index=chunk.chunk_index,
        score=round(chunk.score, 3),
        excerpt=chunk.text,
    )


def _to_error_event(code: str, message: str) -> ErrorEvent:
    return ErrorEvent(
        error=ErrorDetail(code=code, message=message, request_id=request_id_var.get())
    )
