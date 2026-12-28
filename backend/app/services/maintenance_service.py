"""Finds maintenance procedures and past maintenance work in the documents.

Documents have no type field, so their file names decide what they are.
"""

import re
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.document_repository import DocumentRepository
from app.retrieval.tokenizer import tokenize
from app.schemas.search import SearchHit, SearchRequest
from app.services.rag_service import RagService

PROCEDURE_WORDS = {"sop", "procedure", "instruction"}
MAINTENANCE_WORDS = {"maintenance", "repair", "service"}
# SearchRequest accepts at most this many documents.
MAX_DOCUMENTS = 100


def _split_name(file_name: str) -> set[str]:
    """Pump_SOP-v2.pdf -> pump, sop, v, pdf. Tokens are stems, so "procedures" matches too."""
    return set(tokenize(" ".join(re.findall(r"[^\W\d_]+", file_name))))


class MaintenanceService:
    def __init__(self, session: AsyncSession, rag: RagService, tenant_id: str) -> None:
        self._documents = DocumentRepository(session, tenant_id)
        self._rag = rag

    async def find_procedures(self, topic: str, limit: int) -> list[SearchHit]:
        return await self._search(topic, PROCEDURE_WORDS, limit)

    async def find_actions(self, query: str, limit: int) -> list[SearchHit]:
        return await self._search(query, MAINTENANCE_WORDS, limit)

    async def _search(self, question: str, name_words: set[str], limit: int) -> list[SearchHit]:
        document_ids = await self._find_documents(name_words)
        if not document_ids:
            # An empty list would mean "all documents" for the search.
            return []
        request = SearchRequest(question=question, document_ids=document_ids, top_k=limit)
        return (await self._rag.search(request)).results

    async def _find_documents(self, name_words: set[str]) -> list[UUID]:
        terms = {term for word in name_words for term in tokenize(word)}
        names = await self._documents.list_names()
        return [document_id for document_id, name in names if terms & _split_name(name)][
            :MAX_DOCUMENTS
        ]
