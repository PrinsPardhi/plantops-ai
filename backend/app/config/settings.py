"""Application settings, read from environment variables or the root .env file."""

from functools import lru_cache
from pathlib import Path
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

from app.config.agents import AgentSettings
from app.config.auth import AuthSettings
from app.config.graph import GraphSettings
from app.config.limits import LimitSettings
from app.config.llm_fallback import LlmFallbackSettings
from app.config.mcp import McpSettings
from app.config.observability import ObservabilitySettings
from app.config.queue import QueueSettings
from app.config.retrieval import RetrievalSettings

# settings.py -> config -> app -> backend -> plantops-ai
PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """``log_level`` is read from ``PLANTOPS_LOG_LEVEL``, and so on.

    Fields with a ``validation_alias`` use exactly that name instead, because the variable
    is shared with Docker Compose or belongs to an external provider.
    """

    model_config = SettingsConfigDict(
        env_prefix="PLANTOPS_",
        # Nested settings: PLANTOPS_RETRIEVAL__RRF_K sets retrieval.rrf_k.
        env_nested_delimiter="__",
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        # "DEEPINFRA_API_KEY=" in .env means "not set", not "an empty key".
        env_ignore_empty=True,
        # Lets code and tests write Settings(deepinfra_model=...) despite the alias.
        populate_by_name=True,
        extra="ignore",
    )

    # Application
    app_name: str = "PlantOps AI"
    app_version: str = "0.9.0"
    environment: Literal["development", "test", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    api_v1_prefix: str = "/api/v1"
    # Lists are written as JSON in the environment: ["http://localhost:4200"]
    cors_origins: list[str] = ["http://localhost:4200"]

    # Used by the command that creates the first admin. Requests use the tenant of their user.
    default_tenant_id: str = Field("default", min_length=1, max_length=64)

    # PostgreSQL. A full database_url wins over the separate parts.
    database_url: str | None = None
    # Not "localhost": Windows tries IPv6 first, which costs 2 seconds for every new connection.
    postgres_host: str = Field("127.0.0.1", validation_alias="POSTGRES_HOST")
    postgres_port: int = Field(5432, validation_alias="POSTGRES_PORT")
    postgres_db: str = Field("plantops", validation_alias="POSTGRES_DB")
    postgres_user: str = Field("plantops", validation_alias="POSTGRES_USER")
    postgres_password: SecretStr = Field(SecretStr(""), validation_alias="POSTGRES_PASSWORD")
    # Connections per process that stay open, and how many more are allowed for a short time.
    # All processes together must stay below max_connections of PostgreSQL (100 by default).
    database_pool_size: int = Field(10, ge=1, le=100)
    database_max_overflow: int = Field(10, ge=0, le=100)
    # Longest wait for a free connection, and for one query.
    database_pool_timeout_seconds: float = Field(5, gt=0)
    database_query_timeout_seconds: float = Field(30, gt=0)

    # Qdrant. ":memory:" runs it inside the backend process, without saving anything.
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_collection: str = "plantops"

    # Redis. A full redis_url wins over the port.
    redis_url: str | None = None
    redis_port: int = Field(6379, validation_alias="REDIS_PORT")

    # Neo4j
    neo4j_url: str = "bolt://127.0.0.1:7687"
    neo4j_user: str = "neo4j"
    neo4j_password: SecretStr = Field(SecretStr(""), validation_alias="NEO4J_PASSWORD")

    # AI providers. Adding a provider means extending these lists and app/ai/factory.py.
    llm_provider: Literal["deepinfra"] = "deepinfra"
    embedding_provider: Literal["deepinfra", "local"] = "deepinfra"
    # Used by the "local" provider. Must be a model that fastembed supports.
    local_embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    # Models that run on this machine are downloaded to this folder.
    model_cache_folder: Path = PROJECT_ROOT / ".models"
    llm_max_tokens: int = Field(2048, gt=0)
    ai_timeout_seconds: float = Field(60, gt=0)
    deepinfra_api_key: SecretStr | None = Field(None, validation_alias="DEEPINFRA_API_KEY")
    deepinfra_base_url: str = Field(
        "https://api.deepinfra.com/v1/openai", validation_alias="DEEPINFRA_BASE_URL"
    )
    deepinfra_model: str | None = Field(None, validation_alias="DEEPINFRA_MODEL")
    deepinfra_embedding_model: str | None = Field(
        None, validation_alias="DEEPINFRA_EMBEDDING_MODEL"
    )

    # Ingestion
    max_upload_bytes: int = Field(20 * 1024 * 1024, gt=0)
    chunk_size: int = Field(1000, gt=0)
    chunk_overlap: int = Field(150, ge=0)
    # "template" describes chunks with file name, title and location. "model" adds a sentence
    # written by the language model, which costs one call per document section.
    chunk_context: Literal["template", "model"] = "template"

    auth: AuthSettings = AuthSettings()
    limits: LimitSettings = LimitSettings()
    llm_fallback: LlmFallbackSettings = LlmFallbackSettings()
    retrieval: RetrievalSettings = RetrievalSettings()
    graph: GraphSettings = GraphSettings()
    agents: AgentSettings = AgentSettings()
    mcp: McpSettings = McpSettings()
    queue: QueueSettings = QueueSettings()
    observability: ObservabilitySettings = ObservabilitySettings()

    @model_validator(mode="after")
    def _check_production(self) -> Self:
        """Development forgives missing values. In production, the start has to fail instead."""
        if self.environment != "production":
            return self
        missing = []
        if self.auth.jwt_secret is None:
            missing.append("PLANTOPS_AUTH__JWT_SECRET")
        if not self.database_url and not self.postgres_password.get_secret_value():
            missing.append("POSTGRES_PASSWORD")
        if self.graph.enabled and not self.neo4j_password.get_secret_value():
            missing.append("NEO4J_PASSWORD")
        if missing:
            raise ValueError(f"Required in production: {', '.join(missing)}")
        return self

    @property
    def embedding_model(self) -> str:
        """The name of the model that the chosen embedding provider uses."""
        if self.embedding_provider == "local":
            return self.local_embedding_model
        return self.deepinfra_embedding_model or "unconfigured"

    @property
    def mcp_server_names(self) -> list[str]:
        """The MCP servers that exist with these settings."""
        if not self.mcp.enabled:
            return []
        graph = ["graph"] if self.graph.enabled else []
        return ["documents", "database", "maintenance", *graph]

    @property
    def redis_dsn(self) -> str:
        return self.redis_url or f"redis://127.0.0.1:{self.redis_port}/0"

    @property
    def sqlalchemy_url(self) -> str:
        """The connection string, with special characters in the password escaped."""
        if self.database_url:
            return self.database_url
        return URL.create(
            "postgresql+asyncpg",
            username=self.postgres_user,
            password=self.postgres_password.get_secret_value(),
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        ).render_as_string(hide_password=False)


@lru_cache
def get_settings() -> Settings:
    """Return one shared instance, so the environment is read and validated only once."""
    return Settings()
