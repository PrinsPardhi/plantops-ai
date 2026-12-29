"""A Qdrant collection of chunks. The only module that talks to Qdrant.

The dense and the sparse index each own a separate collection and only differ in the kind
of vector they store.
"""

import asyncio
import logging
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from uuid import UUID

from opentelemetry.trace import SpanKind
from qdrant_client import AsyncQdrantClient, models
from qdrant_client.http.exceptions import ApiException

from app.core.exceptions import AppError
from app.observability.tracing import mark_failed, tracer
from app.retrieval.types import ChunkRecord, SearchFilter

logger = logging.getLogger(__name__)

# Keeps each request well below Qdrant's size limit of 32 MB.
UPSERT_BATCH_SIZE = 100
INDEXED_FIELDS = ("tenant_id", "document_id", "file_type")


class ChunkCollection:
    def __init__(self, client: AsyncQdrantClient, name: str) -> None:
        self._client = client
        self._name = name
        self._creation_lock = asyncio.Lock()

    async def add(
        self,
        records: Sequence[ChunkRecord],
        vectors: Sequence[models.VectorStruct],
        *,
        create_options: dict[str, Any],
    ) -> None:
        """Save chunks. ``create_options`` describe the vectors if the collection is new."""
        points = [
            models.PointStruct(id=str(record.id), vector=vector, payload=record.to_payload())
            for record, vector in zip(records, vectors, strict=True)
        ]
        with _qdrant_call("add"):
            await self._ensure_exists(create_options)
            for start in range(0, len(points), UPSERT_BATCH_SIZE):
                await self._client.upsert(
                    self._name, points[start : start + UPSERT_BATCH_SIZE], wait=True
                )

    async def search(
        self,
        query: list[float] | models.SparseVector,
        *,
        limit: int,
        filters: SearchFilter,
        using: str | None = None,
        score_threshold: float | None = None,
    ) -> list[tuple[ChunkRecord, float]]:
        """Return chunks with their scores, best match first."""
        with _qdrant_call("search"):
            if not await self._client.collection_exists(self._name):
                return []
            result = await self._client.query_points(
                self._name,
                query=query,
                using=using,
                query_filter=_to_qdrant_filter(filters),
                limit=limit,
                score_threshold=score_threshold,
                with_payload=True,
            )
        return [
            (ChunkRecord.from_payload(point.payload or {}), point.score) for point in result.points
        ]

    async def delete_document(self, tenant_id: str, document_id: UUID) -> None:
        document = SearchFilter(tenant_id=tenant_id, document_ids=[document_id])
        with _qdrant_call("delete"):
            if await self._client.collection_exists(self._name):
                await self._client.delete(
                    self._name,
                    models.FilterSelector(filter=_to_qdrant_filter(document)),
                    wait=True,
                )

    async def _ensure_exists(self, create_options: dict[str, Any]) -> None:
        # The lock stops two simultaneous uploads from both creating the collection.
        async with self._creation_lock:
            if await self._client.collection_exists(self._name):
                return
            await self._client.create_collection(self._name, **create_options)
            for field_name in INDEXED_FIELDS:
                await self._client.create_payload_index(
                    self._name, field_name, models.PayloadSchemaType.KEYWORD
                )


def _to_qdrant_filter(filters: SearchFilter) -> models.Filter:
    allowed_values = {
        "tenant_id": [filters.tenant_id],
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


@contextmanager
def _qdrant_call(operation: str) -> Iterator[None]:
    """Measure a call and turn Qdrant's errors into AppErrors."""
    with tracer.start_as_current_span(
        f"qdrant.{operation}",
        kind=SpanKind.CLIENT,
        attributes={"db.system.name": "qdrant", "langfuse.observation.type": "retriever"},
        record_exception=False,
        set_status_on_exception=False,
    ):
        try:
            yield
        except ApiException as error:
            mark_failed(error)
            logger.warning("Qdrant call failed", extra={"context": {"error": type(error).__name__}})
            raise AppError(
                "The document search is not available right now.",
                code="vector_store_unavailable",
                status_code=503,
            ) from error
