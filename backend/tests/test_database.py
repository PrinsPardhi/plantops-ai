"""Migrations, and behaviour when the database is missing."""

from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.auth.tokens import TokenContent, create_token
from app.config.settings import Settings
from app.main import create_app

BACKEND = Path(__file__).resolve().parents[1]


def test_migrations_create_exactly_the_tables_of_the_models(settings: Settings) -> None:
    config = Config(BACKEND / "alembic.ini")
    config.attributes["database_url"] = settings.sqlalchemy_url

    command.upgrade(config, "head")

    # Raises an error if a model was changed without adding a migration.
    command.check(config)


def test_old_documents_must_be_uploaded_again_after_the_migration(settings: Settings) -> None:
    config = Config(BACKEND / "alembic.ini")
    config.attributes["database_url"] = settings.sqlalchemy_url
    command.upgrade(config, "0001")
    engine = create_engine(settings.sqlalchemy_url.replace("+aiosqlite", ""))
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO documents (id, file_name, file_type, size_bytes, sha256, status, "
                "chunk_count, file_metadata) "
                "VALUES ('a', 'old.txt', 'txt', 1, 'hash', 'ready', 3, '{}')"
            )
        )

    command.upgrade(config, "head")

    with engine.begin() as connection:
        row = connection.execute(text("SELECT tenant_id, status FROM documents")).one()
    assert tuple(row) == ("default", "failed")
    command.downgrade(config, "0001")
    engine.dispose()


def test_interrupted_documents_are_failed_at_startup(
    client: TestClient, settings: Settings
) -> None:
    document_id = client.post(
        "/api/v1/documents/upload", files={"file": ("note.txt", b"Pump note")}
    ).json()["id"]
    engine = create_engine(settings.sqlalchemy_url.replace("+aiosqlite", ""))
    with engine.begin() as connection:
        connection.execute(text("UPDATE documents SET status = 'processing'"))
    engine.dispose()

    # A second application with the same database stands for the restarted server.
    with TestClient(create_app(settings), headers=dict(client.headers)) as restarted:
        document = restarted.get(f"/api/v1/documents/{document_id}").json()

    assert document["status"] == "failed"
    assert "restart" in document["error_message"]


def test_health_works_while_the_database_is_down(settings: Settings) -> None:
    settings.database_url = "postgresql+asyncpg://user:pass@127.0.0.1:9/none"
    token = create_token(TokenContent(uuid4(), 0), settings.auth)
    headers = {"Authorization": f"Bearer {token}"}

    with TestClient(create_app(settings), headers=headers) as client:
        assert client.get("/api/v1/health").status_code == 200
        response = client.get("/api/v1/documents")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "database_unavailable"
