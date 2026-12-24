"""Long-lived objects that are created once and shared by all requests."""

from dataclasses import dataclass

from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.ai.factory import create_chat_provider, create_embedding_provider
from app.ai.interfaces import ChatProvider, EmbeddingProvider
from app.config.settings import Settings
from app.retrieval.vector_store import VectorStore


@dataclass(frozen=True)
class Resources:
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    vector_store: VectorStore
    chat: ChatProvider
    embeddings: EmbeddingProvider

    async def close(self) -> None:
        await self.vector_store.close()
        await self.engine.dispose()


def create_resources(settings: Settings) -> Resources:
    """Nothing connects here yet: database and Qdrant connections open on first use."""
    engine = create_async_engine(settings.sqlalchemy_url, pool_pre_ping=True)
    return Resources(
        engine=engine,
        # Keeps loaded values readable after a commit, without a hidden extra query.
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        vector_store=VectorStore(
            AsyncQdrantClient(settings.qdrant_url, timeout=10, check_compatibility=False),
            collection=settings.qdrant_collection,
            embedding_model=settings.deepinfra_embedding_model or "unconfigured",
        ),
        chat=create_chat_provider(settings),
        embeddings=create_embedding_provider(settings),
    )
