"""Data and interfaces shared by the retrieval modules."""

from dataclasses import asdict, dataclass, field, replace
from enum import StrEnum
from typing import Any, Protocol, Self
from uuid import UUID


class ScoreType(StrEnum):
    """Scores of different types use different scales and cannot be compared."""

    DENSE = "dense"
    SPARSE = "sparse"
    FUSION = "fusion"
    GRAPH = "graph"
    RERANK = "rerank"


@dataclass(frozen=True)
class SearchFilter:
    """Limits a search. The tenant is required, so it cannot be forgotten.

    Empty lists mean "no limit".
    """

    tenant_id: str
    document_ids: list[UUID] = field(default_factory=list)
    file_types: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class ChunkRecord:
    """A small piece of a document, as stored in both search indexes."""

    id: UUID
    tenant_id: str
    document_id: UUID
    parent_id: UUID
    file_name: str
    file_type: str
    chunk_index: int
    location: str | None
    # The original text, never changed.
    text: str
    # A generated description that is searched together with the text.
    context: str

    @property
    def search_text(self) -> str:
        """What the indexes and the reranker see.

        "The flow was too low" does not say which machine it is about; the context does.
        """
        return f"{self.context}\n{self.text}" if self.context else self.text

    def to_payload(self) -> dict[str, Any]:
        """Convert to values that Qdrant can store as JSON."""
        return {
            key: str(value) if isinstance(value, UUID) else value
            for key, value in asdict(self).items()
        }

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> Self:
        ids = {key: UUID(payload[key]) for key in ("id", "document_id", "parent_id")}
        return cls(**{**payload, **ids})


@dataclass(frozen=True)
class RetrievedChunk:
    """A search result. It collects a score from every stage it passed through."""

    record: ChunkRecord
    scores: dict[ScoreType, float]
    parent_text: str | None = None
    # Relations from the knowledge graph that are written in this section.
    facts: tuple[str, ...] = ()

    @property
    def evidence(self) -> str:
        """The text for the language model: the whole parent section if it was loaded."""
        return self.parent_text or self.record.text

    @property
    def final_score_type(self) -> ScoreType:
        """The last stage that scored this chunk decided its position."""
        return max(self.scores, key=list(ScoreType).index)

    @property
    def final_score(self) -> float:
        return self.scores[self.final_score_type]

    def with_score(self, score_type: ScoreType, score: float) -> Self:
        return replace(self, scores={**self.scores, score_type: score})


class Retriever(Protocol):
    """Implemented by dense and sparse search, so the pipeline can treat them the same."""

    name: str

    async def retrieve(
        self, query: str, *, limit: int, filters: SearchFilter
    ) -> list[RetrievedChunk]:
        """Return at most ``limit`` chunks, best match first."""
        ...


class Reranker(Protocol):
    """Judges how well texts answer a question."""

    async def score(self, question: str, texts: list[str]) -> list[float]:
        """Return one score per text, in the same order. Higher is better."""
        ...
