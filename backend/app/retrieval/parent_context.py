"""Parent context: search in small chunks, but let the model read the whole section.

Small chunks match a question precisely, but may leave out the sentence that explains it.
"""

from dataclasses import replace

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories.section_repository import SectionRepository
from app.retrieval.types import RetrievedChunk


class ParentContextLoader:
    def __init__(self, session_factory: async_sessionmaker[AsyncSession]) -> None:
        self._session_factory = session_factory

    async def load(self, chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
        """Add the parent text. Chunks without a stored parent stay as they are."""
        async with self._session_factory() as session:
            texts = await SectionRepository(session).get_texts(
                [chunk.record.parent_id for chunk in chunks]
            )
        return [replace(chunk, parent_text=texts.get(chunk.record.parent_id)) for chunk in chunks]


def keep_best_chunk_per_parent(chunks: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Otherwise the model would read the same section several times."""
    best: dict[object, RetrievedChunk] = {}
    for chunk in chunks:
        # The list is sorted, so the first chunk of a parent is its best one.
        best.setdefault(chunk.record.parent_id, chunk)
    return list(best.values())
