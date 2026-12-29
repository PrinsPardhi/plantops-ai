"""Long-lived objects that are created once and shared by all requests."""

from dataclasses import dataclass

from celery import Celery
from langgraph.checkpoint.base import BaseCheckpointSaver
from neo4j import AsyncDriver, AsyncGraphDatabase
from qdrant_client import AsyncQdrantClient
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.agents.checkpoints import ThreadedPostgresSaver, create_checkpointer
from app.agents.workflow import AgentWorkflow, create_workflow
from app.ai.factory import create_chat_provider, create_embedding_provider
from app.ai.interfaces import ChatProvider, EmbeddingProvider
from app.config.settings import Settings
from app.graph.extraction import GraphExtractor
from app.graph.indexer import GraphIndexer
from app.graph.repository import GraphRepository
from app.graph.retriever import GraphRetriever
from app.ingestion.contextualization import (
    Contextualizer,
    ModelContextualizer,
    TemplateContextualizer,
)
from app.ingestion.pipeline import IngestionPipeline
from app.jobs.queue import create_celery
from app.jobs.runner import JobRunner
from app.limits.counters import Counter, create_counter
from app.limits.rate_limiter import RateLimiter
from app.limits.token_budget import BudgetedChat
from app.mcp.client import McpToolClient
from app.observability.database import observe_engine
from app.retrieval.dense import DenseRetriever
from app.retrieval.parent_context import ParentContextLoader
from app.retrieval.pipeline import RetrievalPipeline
from app.retrieval.query_planning import QueryPlanner
from app.retrieval.reranker import CrossEncoderReranker
from app.retrieval.search_index import SearchIndex
from app.retrieval.sparse import SparseRetriever
from app.retrieval.types import Reranker


@dataclass(frozen=True)
class Resources:
    engine: AsyncEngine
    session_factory: async_sessionmaker[AsyncSession]
    qdrant: AsyncQdrantClient
    neo4j: AsyncDriver
    chat: ChatProvider
    search_index: SearchIndex
    ingestion: IngestionPipeline
    # Runs jobs in this process. With Celery, only the evaluation commands use it.
    jobs: JobRunner
    # None if jobs run in the API process.
    celery: Celery | None
    retrieval: RetrievalPipeline
    # None if the knowledge graph is switched off.
    graph: GraphRepository | None
    graph_indexer: GraphIndexer | None
    agent_workflow: AgentWorkflow
    checkpointer: BaseCheckpointSaver[str]
    # None if MCP is switched off.
    mcp_client: McpToolClient | None
    counter: Counter
    rate_limiter: RateLimiter

    async def close(self) -> None:
        if isinstance(self.checkpointer, ThreadedPostgresSaver):
            await self.checkpointer.close()
        await self.counter.close()
        await self.qdrant.close()
        await self.neo4j.close()
        await self.engine.dispose()


def create_resources(
    settings: Settings,
    *,
    chat: ChatProvider | None = None,
    embeddings: EmbeddingProvider | None = None,
    reranker: Reranker | None = None,
) -> Resources:
    """Connect all modules. Tests pass fake AI models, everything else comes from the settings.

    Nothing connects or loads here yet: connections and models open on first use.
    """
    counter = create_counter(settings)
    chat = BudgetedChat(chat or create_chat_provider(settings), counter, settings.limits)
    options = settings.retrieval

    engine = _create_engine(settings)
    observe_engine(engine)
    # Keeps loaded values readable after a commit, without a hidden extra query.
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    qdrant = AsyncQdrantClient(settings.qdrant_url, timeout=10, check_compatibility=False)

    dense = DenseRetriever(
        qdrant,
        embeddings or create_embedding_provider(settings),
        collection_prefix=settings.qdrant_collection,
        embedding_model=settings.embedding_model,
        score_threshold=options.dense_score_threshold,
    )
    sparse = SparseRetriever(
        qdrant,
        collection_prefix=settings.qdrant_collection,
        k1=options.bm25_k1,
        b=options.bm25_b,
        average_length=options.bm25_average_length,
    )
    search_index = SearchIndex(dense=dense, sparse=sparse)

    neo4j = AsyncGraphDatabase.driver(
        settings.neo4j_url,
        auth=(settings.neo4j_user, settings.neo4j_password.get_secret_value()),
        connection_timeout=5,
        # The driver would otherwise retry for 30 seconds while the user is waiting.
        max_transaction_retry_time=5,
    )
    graph: GraphRepository | None = None
    graph_indexer: GraphIndexer | None = None
    graph_retriever: GraphRetriever | None = None
    if settings.graph.enabled:
        graph = GraphRepository(neo4j, timeout_seconds=settings.graph.query_timeout_seconds)
        graph_indexer = GraphIndexer(
            session_factory=session_factory,
            extractor=GraphExtractor(
                chat,
                batch_size=settings.graph.extraction_batch_size,
                min_confidence=settings.graph.min_confidence,
            ),
            repository=graph,
            timeout_seconds=settings.queue.job_timeout_seconds,
        )
        graph_retriever = GraphRetriever(graph, session_factory, settings.graph)

    ingestion = IngestionPipeline(
        session_factory=session_factory,
        search_index=search_index,
        contextualizer=_create_contextualizer(settings, chat),
        graph_indexer=graph_indexer,
        timeout_seconds=settings.queue.job_timeout_seconds,
        parent_size=options.parent_context_size,
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
    )
    checkpointer = create_checkpointer(settings)
    return Resources(
        celery=create_celery(settings) if settings.queue.mode == "celery" else None,
        jobs=JobRunner(ingestion, graph_indexer, settings.queue),
        ingestion=ingestion,
        engine=engine,
        checkpointer=checkpointer,
        counter=counter,
        rate_limiter=RateLimiter(counter, settings.limits),
        mcp_client=McpToolClient(settings.mcp, settings.mcp_server_names)
        if settings.mcp.enabled
        else None,
        agent_workflow=create_workflow(
            checkpointer, step_timeout_seconds=settings.agents.step_timeout_seconds
        ),
        session_factory=session_factory,
        qdrant=qdrant,
        neo4j=neo4j,
        chat=chat,
        graph=graph,
        graph_indexer=graph_indexer,
        search_index=search_index,
        retrieval=RetrievalPipeline(
            dense=dense,
            sparse=sparse,
            planner=QueryPlanner(chat),
            reranker=reranker
            or CrossEncoderReranker(
                options.reranker_model, cache_folder=settings.model_cache_folder
            ),
            parent_context=ParentContextLoader(session_factory),
            graph=graph_retriever,
            settings=options,
        ),
    )


def _create_engine(settings: Settings) -> AsyncEngine:
    if not settings.sqlalchemy_url.startswith("postgresql"):
        # Tests use SQLite, which has none of these options.
        return create_async_engine(settings.sqlalchemy_url)
    return create_async_engine(
        settings.sqlalchemy_url,
        # Replaces connections that PostgreSQL closed in the meantime, for example by a restart.
        pool_pre_ping=True,
        pool_size=settings.database_pool_size,
        max_overflow=settings.database_max_overflow,
        pool_timeout=settings.database_pool_timeout_seconds,
        connect_args={"timeout": 5, "command_timeout": settings.database_query_timeout_seconds},
    )


def _create_contextualizer(settings: Settings, chat: ChatProvider) -> Contextualizer:
    if settings.chunk_context == "model":
        return ModelContextualizer(chat)
    return TemplateContextualizer()
