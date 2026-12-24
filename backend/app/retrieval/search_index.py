"""Keeps the dense and the sparse index in sync.

Every change goes through this class, so a document cannot be deleted from one index and
still be found through the other.
"""

from uuid import UUID

from app.retrieval.dense import DenseRetriever
from app.retrieval.sparse import SparseRetriever
from app.retrieval.types import ChunkRecord


class SearchIndex:
    def __init__(self, *, dense: DenseRetriever, sparse: SparseRetriever) -> None:
        self._dense = dense
        self._sparse = sparse

    async def add(self, records: list[ChunkRecord]) -> None:
        await self._dense.add(records)
        await self._sparse.add(records)

    async def delete_document(self, tenant_id: str, document_id: UUID) -> None:
        await self._dense.delete_document(tenant_id, document_id)
        await self._sparse.delete_document(tenant_id, document_id)
