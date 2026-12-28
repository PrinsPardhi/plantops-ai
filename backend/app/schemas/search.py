"""Search requests and results."""

from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.config.retrieval import RetrievalStrategy
from app.ingestion.validation import DocumentType
from app.retrieval.query_planning import QuestionType
from app.retrieval.types import ScoreType


class SearchRequest(BaseModel):
    question: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
    ]
    document_ids: list[UUID] = Field([], max_length=100, description="Empty: all documents")
    file_types: list[DocumentType] = Field([], description="Empty: all file types")
    top_k: int | None = Field(None, ge=1, le=20, description="Empty: the configured default")
    strategy: RetrievalStrategy | None = Field(None, description="Empty: the configured default")


class SearchHit(BaseModel):
    document_id: UUID
    file_name: str
    location: str | None
    chunk_index: int
    # One score per stage the chunk passed through. Different types cannot be compared.
    scores: dict[ScoreType, float]
    text: str
    context: str
    parent_text: str | None
    # Relations from the knowledge graph, such as "EL-8 EXPERIENCED INC-2026-0127".
    facts: list[str]


class StageTiming(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    duration_ms: float


class SearchDiagnostics(BaseModel):
    """Explains how the results were found. Warnings name the steps that were skipped."""

    model_config = ConfigDict(from_attributes=True)

    strategy: RetrievalStrategy
    question_type: QuestionType
    queries: list[str]
    candidate_count: int
    graph_section_count: int
    stages: list[StageTiming]
    warnings: list[str]


class SearchResponse(BaseModel):
    results: list[SearchHit]
    diagnostics: SearchDiagnostics
