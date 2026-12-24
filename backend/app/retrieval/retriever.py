"""Dense retrieval: embeds the question and finds the closest chunks.

Later phases can add BM25 and reranking here without changing the callers.
"""

from app.ai.interfaces import EmbeddingProvider
from app.retrieval.vector_store import RetrievedChunk, SearchFilter, VectorStore


class Retriever:
    def __init__(
        self,
        *,
        embeddings: EmbeddingProvider,
        vector_store: VectorStore,
        default_top_k: int,
        score_threshold: float,
    ) -> None:
        self._embeddings = embeddings
        self._vector_store = vector_store
        self._default_top_k = default_top_k
        self._score_threshold = score_threshold

    async def retrieve(
        self, question: str, *, filters: SearchFilter, top_k: int | None = None
    ) -> list[RetrievedChunk]:
        """Return the best chunks, or an empty list if nothing is similar enough."""
        vector = await self._embeddings.embed_query(question)
        return await self._vector_store.search(
            vector,
            top_k=top_k or self._default_top_k,
            score_threshold=self._score_threshold,
            filters=filters,
        )
