"""All settings that influence search quality, in one place.

Set them in .env with a double underscore, e.g. ``final_top_k`` is read from
``PLANTOPS_RETRIEVAL__FINAL_TOP_K``.
"""

from enum import StrEnum

from pydantic import BaseModel, Field


class RetrievalStrategy(StrEnum):
    """Presets from simple to complete. Each request can choose one."""

    DENSE = "dense"
    SPARSE = "sparse"
    HYBRID = "hybrid"
    HYBRID_RERANK = "hybrid_rerank"
    GRAPH = "graph"
    ADVANCED = "advanced"


class RetrievalSettings(BaseModel):
    strategy: RetrievalStrategy = RetrievalStrategy.HYBRID_RERANK

    # Dense search: how many chunks to fetch, and the minimum cosine similarity.
    # The right minimum depends on the embedding model.
    dense_top_k: int = Field(20, ge=1, le=100)
    dense_score_threshold: float = Field(0.4, ge=-1, le=1)

    # Sparse search. k1 limits the effect of repeated words, b the effect of chunk length.
    # The average length is a number of words after removing very common ones.
    sparse_top_k: int = Field(20, ge=1, le=100)
    bm25_k1: float = Field(1.2, ge=0)
    bm25_b: float = Field(0.75, ge=0, le=1)
    bm25_average_length: float = Field(60, gt=0)

    # Reciprocal Rank Fusion. A higher value reduces the advantage of the very first ranks.
    rrf_k: int = Field(60, ge=1)

    # Reranking. candidate_count chunks are scored, and final_top_k reach the model.
    rerank_enabled: bool = True
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    candidate_count: int = Field(20, ge=1, le=100)
    # Drops chunks that the reranker finds irrelevant. Empty: keep all.
    reranker_min_score: float | None = None
    final_top_k: int = Field(5, ge=1, le=20)

    # The remaining techniques belong to the "advanced" strategy and can be disabled one by one.
    multi_query_enabled: bool = True
    multi_query_count: int = Field(3, ge=1, le=5)
    decomposition_enabled: bool = True
    decomposition_max_questions: int = Field(4, ge=2, le=6)
    parent_context_enabled: bool = True
    # Characters per parent section. Applies to documents uploaded afterwards.
    parent_context_size: int = Field(2000, ge=200, le=10_000)
