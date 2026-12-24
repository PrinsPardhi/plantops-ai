"""Dense retrieval: finds texts with a similar meaning, even if they use other words.

Weak at exact codes: "P-802" and "P-803" look almost the same to an embedding model.
"""

import re
from uuid import UUID

from qdrant_client import AsyncQdrantClient, models

from app.ai.interfaces import EmbeddingProvider
from app.retrieval.chunk_collection import ChunkCollection
from app.retrieval.types import ChunkRecord, RetrievedChunk, ScoreType, SearchFilter


class DenseRetriever:
    """Implements Retriever."""

    name = "dense"

    def __init__(
        self,
        client: AsyncQdrantClient,
        embeddings: EmbeddingProvider,
        *,
        collection_prefix: str,
        embedding_model: str,
        score_threshold: float,
    ) -> None:
        # Vectors from different models cannot be compared, so each model gets a collection.
        model_name = re.sub(r"[^a-z0-9]+", "-", embedding_model.lower()).strip("-")
        self._collection = ChunkCollection(client, f"{collection_prefix}-dense-{model_name}")
        self._embeddings = embeddings
        self._score_threshold = score_threshold

    async def add(self, records: list[ChunkRecord]) -> None:
        vectors = await self._embeddings.embed_documents([record.search_text for record in records])
        parameters = models.VectorParams(size=len(vectors[0]), distance=models.Distance.COSINE)
        await self._collection.add(records, vectors, create_options={"vectors_config": parameters})

    async def retrieve(
        self, query: str, *, limit: int, filters: SearchFilter
    ) -> list[RetrievedChunk]:
        vector = await self._embeddings.embed_query(query)
        results = await self._collection.search(
            vector, limit=limit, filters=filters, score_threshold=self._score_threshold
        )
        return [RetrievedChunk(record, {ScoreType.DENSE: score}) for record, score in results]

    async def delete_document(self, tenant_id: str, document_id: UUID) -> None:
        await self._collection.delete_document(tenant_id, document_id)
