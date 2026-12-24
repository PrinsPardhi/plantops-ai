"""Sparse retrieval with BM25: finds texts that contain the words of the question.

Strong at exact codes and names, but blind to synonyms.

BM25 multiplies two numbers for every word that question and chunk share:
1. How important the word is in this chunk. Calculated here when the chunk is indexed.
2. How rare the word is in all chunks (IDF). Calculated by Qdrant during the search, so it
   stays correct when documents are added or deleted.
"""

import zlib
from collections import Counter
from uuid import UUID

from qdrant_client import AsyncQdrantClient, models

from app.retrieval.chunk_collection import ChunkCollection
from app.retrieval.tokenizer import tokenize
from app.retrieval.types import ChunkRecord, RetrievedChunk, ScoreType, SearchFilter

VECTOR_NAME = "bm25"


class SparseRetriever:
    """Implements Retriever. Works without any AI model."""

    name = "sparse"

    def __init__(
        self,
        client: AsyncQdrantClient,
        *,
        collection_prefix: str,
        k1: float,
        b: float,
        average_length: float,
    ) -> None:
        self._collection = ChunkCollection(client, f"{collection_prefix}-bm25")
        self._k1 = k1
        self._b = b
        # Real BM25 uses the exact average, which would change with every upload and force us
        # to index everything again. A fixed estimate is the usual compromise.
        self._average_length = average_length

    async def add(self, records: list[ChunkRecord]) -> None:
        vectors: list[models.VectorStruct] = [
            {VECTOR_NAME: self._weigh_words(record.search_text)} for record in records
        ]
        await self._collection.add(
            records,
            vectors,
            create_options={
                "vectors_config": {},
                "sparse_vectors_config": {
                    VECTOR_NAME: models.SparseVectorParams(modifier=models.Modifier.IDF)
                },
            },
        )

    async def retrieve(
        self, query: str, *, limit: int, filters: SearchFilter
    ) -> list[RetrievedChunk]:
        word_ids = sorted({_word_id(word) for word in tokenize(query)})
        if not word_ids:
            return []
        results = await self._collection.search(
            models.SparseVector(indices=word_ids, values=[1.0] * len(word_ids)),
            using=VECTOR_NAME,
            limit=limit,
            filters=filters,
        )
        return [RetrievedChunk(record, {ScoreType.SPARSE: score}) for record, score in results]

    async def delete_document(self, tenant_id: str, document_id: UUID) -> None:
        await self._collection.delete_document(tenant_id, document_id)

    def _weigh_words(self, text: str) -> models.SparseVector:
        """Calculate the first BM25 number for every word of a chunk."""
        words = tokenize(text)
        # Long chunks contain more words by chance, so each word counts a little less.
        length_factor = 1 - self._b + self._b * len(words) / self._average_length
        counts = Counter(_word_id(word) for word in words)
        return models.SparseVector(
            indices=list(counts),
            values=[
                count * (self._k1 + 1) / (count + self._k1 * length_factor)
                for count in counts.values()
            ],
        )


def _word_id(word: str) -> int:
    """Qdrant needs numbers instead of words. crc32 always gives a word the same number."""
    return zlib.crc32(word.encode())
