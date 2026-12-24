"""Stores chunks in Qdrant and searches them. The only module that knows Qdrant."""

import asyncio
import logging
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import UUID, uuid5

from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ApiException

from app.core.exceptions import AppError
from app.ingestion.chunking import Chunk

logger = logging.getLogger(__name__)

# Keeps each request well below Qdrant's size limit of 32 MB.
UPSERT_BATCH_SIZE = 100


@dataclass(frozen=True)
class SearchFilter:
    """Limits a search. Empty lists mean "no limit"."""

    document_ids: list[UUID] = field(default_factory=list)
    file_types: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class RetrievedChunk:
    document_id: UUID
    file_name: str
    file_type: str
    chunk_index: int
    location: str | None
    text: str
    score: float


class VectorStore:
    def __init__(self, client: AsyncQdrantClient, *, collection: str, embedding_model: str) -> None:
        self._client = client
        # Vectors from different models cannot be compared, so each model gets a collection.
        model_name = re.sub(r"[^a-z0-9]+", "-", embedding_model.lower()).strip("-")
        self._collection = f"{collection}-{model_name}"
        self._creation_lock = asyncio.Lock()

    async def add(
        self,
        *,
        document_id: UUID,
        file_name: str,
        file_type: str,
        chunks: list[Chunk],
        vectors: list[list[float]],
    ) -> None:
        points = [
            models.PointStruct(
                # The same chunk always gets the same ID, so indexing twice cannot duplicate it.
                id=str(uuid5(document_id, str(chunk.index))),
                vector=vector,
                payload={
                    "document_id": str(document_id),
                    "file_name": file_name,
                    "file_type": file_type,
                    "chunk_index": chunk.index,
                    "location": chunk.location,
                    "text": chunk.text,
                },
            )
            for chunk, vector in zip(chunks, vectors, strict=True)
        ]
        with _translate_errors():
            await self._ensure_collection(vector_size=len(vectors[0]))
            for start in range(0, len(points), UPSERT_BATCH_SIZE):
                await self._client.upsert(
                    self._collection, points[start : start + UPSERT_BATCH_SIZE], wait=True
                )

    async def search(
        self, vector: list[float], *, top_k: int, score_threshold: float, filters: SearchFilter
    ) -> list[RetrievedChunk]:
        """Return at most ``top_k`` chunks above the threshold, best match first."""
        with _translate_errors():
            if not await self._client.collection_exists(self._collection):
                return []
            result = await self._client.query_points(
                self._collection,
                query=vector,
                query_filter=_to_qdrant_filter(filters),
                limit=top_k,
                score_threshold=score_threshold,
                with_payload=True,
            )
        return [_to_chunk(point) for point in result.points]

    async def delete_document(self, document_id: UUID) -> None:
        with _translate_errors():
            if await self._client.collection_exists(self._collection):
                document_filter = _to_qdrant_filter(SearchFilter(document_ids=[document_id]))
                await self._client.delete(
                    self._collection, models.FilterSelector(filter=document_filter), wait=True
                )

    async def close(self) -> None:
        await self._client.close()

    async def _ensure_collection(self, *, vector_size: int) -> None:
        # The lock stops two simultaneous uploads from both creating the collection.
        async with self._creation_lock:
            if await self._client.collection_exists(self._collection):
                return
            await self._client.create_collection(
                self._collection,
                vectors_config=models.VectorParams(
                    size=vector_size, distance=models.Distance.COSINE
                ),
            )
            for field_name in ("document_id", "file_type"):
                await self._client.create_payload_index(
                    self._collection, field_name, models.PayloadSchemaType.KEYWORD
                )


def _to_qdrant_filter(filters: SearchFilter) -> models.Filter:
    allowed_values = {
        "document_id": [str(document_id) for document_id in filters.document_ids],
        "file_type": filters.file_types,
    }
    return models.Filter(
        must=[
            models.FieldCondition(key=key, match=models.MatchAny(any=values))
            for key, values in allowed_values.items()
            if values
        ]
    )


def _to_chunk(point: models.ScoredPoint) -> RetrievedChunk:
    payload = point.payload or {}
    return RetrievedChunk(
        document_id=UUID(payload["document_id"]),
        file_name=payload["file_name"],
        file_type=payload["file_type"],
        chunk_index=payload["chunk_index"],
        location=payload["location"],
        text=payload["text"],
        score=point.score,
    )


@contextmanager
def _translate_errors() -> Iterator[None]:
    try:
        yield
    except ApiException as error:
        logger.warning("Qdrant call failed", extra={"context": {"error": type(error).__name__}})
        raise AppError(
            "The document search is not available right now.",
            code="vector_store_unavailable",
            status_code=503,
        ) from error
