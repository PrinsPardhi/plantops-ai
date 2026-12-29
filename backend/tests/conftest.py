"""Shared test fixtures.

Tests use the real application with a temporary SQLite database, an in-memory Qdrant and
fake AI providers. They need neither Docker nor an API key.
"""

import os
import socket
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from fpdf import FPDF
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.auth.passwords import hash_password
from app.auth.permissions import Role
from app.auth.tokens import TokenContent, create_token
from app.config.auth import AuthSettings
from app.config.graph import GraphSettings
from app.config.retrieval import RetrievalSettings
from app.config.settings import PROJECT_ROOT, Settings
from app.core.resources import Resources, create_resources
from app.main import create_app
from app.models.base import Base
from app.models.user import User
from tests.fakes import FakeChat, FakeEmbeddings, FakeReranker

SAMPLE_DATA = PROJECT_ROOT / "sample-data"
# Only exists in temporary test databases. Hashing is slow on purpose, so all test users
# share one hash.
PASSWORD = "test-password-123"  # noqa: S105
PASSWORD_HASH = hash_password(PASSWORD)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    database = (tmp_path / "test.db").as_posix()
    # _env_file=None keeps tests independent of the developer's own .env file.
    return Settings(
        _env_file=None,
        environment="test",
        database_url=f"sqlite+aiosqlite:///{database}",
        qdrant_url=":memory:",
        auth=AuthSettings(jwt_secret=SecretStr("only-for-tests-" * 3)),
        # Word counts give lower scores than a real embedding model.
        retrieval=RetrievalSettings(dense_score_threshold=0.15),
        # Only the tests in test_graph_neo4j.py switch it on: they need a real Neo4j.
        graph=GraphSettings(enabled=False),
    )


@pytest.fixture
def embeddings() -> FakeEmbeddings:
    return FakeEmbeddings()


@pytest.fixture
def chat() -> FakeChat:
    return FakeChat()


@pytest.fixture
def reranker() -> FakeReranker:
    return FakeReranker()


@pytest.fixture
def resources(
    settings: Settings, embeddings: FakeEmbeddings, chat: FakeChat, reranker: FakeReranker
) -> Resources:
    """The real modules with fake AI models and an empty database."""
    engine = create_engine(settings.sqlalchemy_url.replace("+aiosqlite", ""))
    Base.metadata.create_all(engine)
    engine.dispose()
    return create_resources(settings, embeddings=embeddings, chat=chat, reranker=reranker)


@pytest.fixture
def app(settings: Settings, resources: Resources) -> FastAPI:
    app = create_app(settings, resources)
    if resources.mcp_client:
        # The agents reach the MCP servers of this application without a network.
        resources.mcp_client.transport = httpx2.ASGITransport(app=app)
    return app


@pytest.fixture
def client(app: FastAPI, settings: Settings) -> Iterator[TestClient]:
    """Signed in as an admin of the default tenant."""
    # "with" runs the startup and shutdown code. TestClient also waits for background tasks,
    # so a document is fully processed when the upload call returns.
    with TestClient(app) as test_client:
        sign_in(test_client, settings)
        yield test_client


@pytest.fixture
def el8_report() -> bytes:
    return (SAMPLE_DATA / "EL-8 maintenance report.pdf").read_bytes()


@pytest.fixture
def postgres_settings() -> Settings:
    """The developer's PostgreSQL. Tests that use it must remove what they create."""
    real = Settings()
    try:
        with socket.create_connection((real.postgres_host, real.postgres_port), timeout=2):
            return real
    except OSError:
        if os.environ.get("REQUIRE_SERVICES"):
            raise
        pytest.skip("PostgreSQL is not running")


@pytest.fixture
def redis_url() -> str:
    """The developer's Redis. Tests that use it must remove what they create."""
    real = Settings()
    try:
        with socket.create_connection(("127.0.0.1", real.redis_port), timeout=2):
            return real.redis_dsn
    except OSError:
        if os.environ.get("REQUIRE_SERVICES"):
            raise
        pytest.skip("Redis is not running")


def sign_in(
    client: TestClient,
    settings: Settings,
    *,
    role: Role = Role.ADMIN,
    tenant_id: str | None = None,
    email: str = "admin@example.com",
) -> None:
    """Create a user and send their token with all further requests of this client."""
    engine = create_engine(settings.sqlalchemy_url.replace("+aiosqlite", ""))
    with Session(engine) as session:
        user = User(
            tenant_id=tenant_id or settings.default_tenant_id,
            email=email,
            password_hash=PASSWORD_HASH,
            role=role,
        )
        session.add(user)
        session.commit()
        token = create_token(TokenContent(user.id, user.token_version), settings.auth)
    engine.dispose()
    client.headers["Authorization"] = f"Bearer {token}"


def make_pdf(*pages: str) -> bytes:
    pdf = FPDF()
    pdf.set_font("helvetica", size=11)
    for text in pages:
        pdf.add_page()
        if text:
            pdf.multi_cell(0, 6, text)
    return bytes(pdf.output())


def upload(client: TestClient, name: str, content: bytes) -> str:
    """Upload a file that must be accepted and return its ID."""
    response = client.post("/api/v1/documents/upload", files={"file": (name, content)})
    assert response.status_code == 202, response.text
    return str(response.json()["id"])
