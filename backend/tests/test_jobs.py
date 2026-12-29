"""Background jobs: retries, repeated jobs, versions, and the real queue."""

import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
import redis
from celery import Celery
from celery.contrib.testing.worker import start_worker
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.config.queue import QueueSettings
from app.config.settings import Settings
from app.core.exceptions import AppError, RetryLaterError, is_temporary
from app.core.resources import Resources, create_resources
from app.jobs.queue import create_celery
from app.jobs.worker import WorkerRuntime, register_jobs, requeue_stuck_jobs
from app.main import create_app
from tests.conftest import sign_in, upload
from tests.fakes import FakeChat, FakeEmbeddings, FakeReranker

DOCUMENTS = "/api/v1/documents"
OLD_RULE = b"Pump SOP. Check the pressure every 30 days."
NEW_RULE = b"Pump SOP. Check the pressure every 7 days."
UNAVAILABLE = AppError("The AI provider is not available right now.", status_code=503)


@pytest.fixture
def settings(settings: Settings) -> Settings:
    settings.queue = QueueSettings(retry_delay_seconds=0)
    return settings


def in_app[Result](client: TestClient, function: Callable[[], Awaitable[Result]]) -> Result:
    assert client.portal is not None
    return client.portal.call(function)


def get(client: TestClient, document_id: str) -> dict[str, Any]:
    document: dict[str, Any] = client.get(f"{DOCUMENTS}/{document_id}").json()
    return document


def search(client: TestClient) -> list[str]:
    body = client.post("/api/v1/search", json={"question": "pump pressure check"}).json()
    return [result["text"] for result in body["results"]]


def execute(settings: Settings, statement: str, **values: object) -> None:
    """Change the database directly, to create situations such as a crash."""
    engine = create_engine(settings.sqlalchemy_url.replace("+aiosqlite", ""))
    with engine.begin() as connection:
        connection.execute(text(statement), values)
    engine.dispose()


def fail_times(embeddings: FakeEmbeddings, monkeypatch: pytest.MonkeyPatch, times: int) -> None:
    """The first calls fail for a temporary reason, the following ones work."""
    original = embeddings.embed_documents
    calls = 0

    async def embed(texts: list[str]) -> list[list[float]]:
        nonlocal calls
        calls += 1
        if calls <= times:
            raise UNAVAILABLE
        return await original(texts)

    monkeypatch.setattr(embeddings, "embed_documents", embed)


# --- Retries ---


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (UNAVAILABLE, True),
        (TimeoutError(), True),
        (ConnectionRefusedError(), True),
        (AppError("The file is damaged.", status_code=422), False),
        (ValueError("a bug"), False),
    ],
)
def test_only_some_errors_are_temporary(error: Exception, expected: bool) -> None:
    assert is_temporary(error) is expected


def test_the_wait_doubles() -> None:
    settings = QueueSettings(retry_delay_seconds=10)

    assert [settings.get_delay(attempt) for attempt in (1, 2, 3)] == [10, 20, 40]


@pytest.mark.parametrize(("failures", "status"), [(2, "ready"), (3, "failed")])
def test_temporary_errors_are_retried_a_limited_number_of_times(
    client: TestClient,
    embeddings: FakeEmbeddings,
    monkeypatch: pytest.MonkeyPatch,
    failures: int,
    status: str,
) -> None:
    fail_times(embeddings, monkeypatch, failures)

    document = get(client, upload(client, "pump.txt", OLD_RULE))

    assert document["status"] == status
    assert (document["error_message"] is None) == (status == "ready")


def test_a_document_waits_visibly_between_two_attempts(
    client: TestClient, resources: Resources, embeddings: FakeEmbeddings, settings: Settings
) -> None:
    document_id = upload(client, "pump.txt", OLD_RULE)
    execute(settings, "UPDATE documents SET status = 'pending'")
    embeddings.error = UNAVAILABLE

    with pytest.raises(RetryLaterError):
        in_app(client, lambda: resources.ingestion.run(UUID(document_id), may_retry=True))

    document = get(client, document_id)
    assert (document["status"], document["error_message"]) == ("pending", UNAVAILABLE.message)
    # No half-finished document can be found.
    assert search(client) == []


# --- Repeated jobs ---


def test_running_a_job_twice_does_the_work_once(
    client: TestClient, resources: Resources, embeddings: FakeEmbeddings
) -> None:
    document_id = upload(client, "pump.txt", OLD_RULE)
    count = len(embeddings.embedded_texts)

    assert in_app(client, lambda: resources.ingestion.run(UUID(document_id))) is False

    assert len(embeddings.embedded_texts) == count
    assert len(search(client)) == 1


@pytest.mark.parametrize(("minutes", "runs"), [(1, False), (60, True)])
def test_a_job_is_only_taken_over_after_a_crash(
    client: TestClient, resources: Resources, settings: Settings, minutes: int, runs: bool
) -> None:
    document_id = upload(client, "pump.txt", OLD_RULE)
    execute(
        settings,
        "UPDATE documents SET status = 'processing', status_changed_at = :time",
        time=(datetime.now(UTC) - timedelta(minutes=minutes)).strftime("%Y-%m-%d %H:%M:%S.%f"),
    )

    assert in_app(client, lambda: resources.ingestion.run(UUID(document_id))) is runs

    # Repeating a job that stopped halfway leaves no duplicates.
    assert len(search(client)) == 1


def test_a_lost_job_that_is_sent_again_is_not_refused(
    client: TestClient,
    resources: Resources,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """With a short time limit, these two once had different ideas of "lost"."""
    settings.queue.job_timeout_seconds = 5
    monkeypatch.setattr(resources.ingestion, "_timeout_seconds", 5)
    document_id = upload(client, "pump.txt", OLD_RULE)
    execute(
        settings,
        "UPDATE documents SET status = 'processing', status_changed_at = :time",
        time=(datetime.now(UTC) - timedelta(seconds=11)).strftime("%Y-%m-%d %H:%M:%S.%f"),
    )

    # The queue is not used: nobody has to receive the job.
    celery = SimpleNamespace(send_task=lambda *_, **__: None)
    assert in_app(client, lambda: requeue_stuck_jobs(cast(Celery, celery), settings)) == 1
    assert in_app(client, lambda: resources.ingestion.run(UUID(document_id))) is True


# --- Trying again ---


def test_failed_document_can_be_retried_without_an_upload(
    client: TestClient, embeddings: FakeEmbeddings
) -> None:
    embeddings.error = AppError("Wrong model.")
    document_id = upload(client, "pump.txt", OLD_RULE)
    assert get(client, document_id)["status"] == "failed"
    embeddings.error = None

    assert client.post(f"{DOCUMENTS}/{document_id}/retry").status_code == 202

    assert get(client, document_id)["status"] == "ready"
    assert client.post(f"{DOCUMENTS}/{document_id}/retry").status_code == 409


def test_documents_without_a_stored_file_explain_what_to_do(
    client: TestClient, settings: Settings
) -> None:
    """Documents from before this feature have no stored file."""
    document_id = upload(client, "pump.txt", OLD_RULE)
    execute(settings, "DELETE FROM document_files")
    execute(settings, "UPDATE documents SET status = 'failed'")

    client.post(f"{DOCUMENTS}/{document_id}/retry")

    assert "Upload it again" in get(client, document_id)["error_message"]


def test_lost_documents_can_be_retried_or_deleted(client: TestClient, settings: Settings) -> None:
    document_id = upload(client, "pump.txt", OLD_RULE)
    execute(settings, "UPDATE documents SET status = 'processing'")
    assert client.delete(f"{DOCUMENTS}/{document_id}").status_code == 409
    assert client.post(f"{DOCUMENTS}/{document_id}/retry").status_code == 409

    execute(settings, "UPDATE documents SET status_changed_at = '2026-01-01 00:00:00.000000'")

    assert client.post(f"{DOCUMENTS}/{document_id}/retry").status_code == 202
    assert get(client, document_id)["status"] == "ready"


# --- Versions ---


def test_a_new_version_replaces_the_old_one_in_the_search(client: TestClient) -> None:
    old_id = upload(client, "Pump SOP.txt", OLD_RULE)
    new_id = upload(client, "Pump SOP.txt", NEW_RULE)

    old, new = get(client, old_id), get(client, new_id)
    assert (old["version"], old["status"]) == (1, "superseded")
    assert (new["version"], new["status"]) == (2, "ready")
    assert search(client) == [NEW_RULE.decode()]


def test_the_old_version_stays_until_the_new_one_is_ready(
    client: TestClient, embeddings: FakeEmbeddings
) -> None:
    old_id = upload(client, "Pump SOP.txt", OLD_RULE)
    embeddings.error = AppError("Wrong model.")
    new_id = upload(client, "Pump SOP.txt", NEW_RULE)
    embeddings.error = None

    assert get(client, new_id)["status"] == "failed"
    assert get(client, old_id)["status"] == "ready"
    assert search(client) == [OLD_RULE.decode()]


def test_a_slow_old_version_does_not_replace_a_newer_one(
    client: TestClient, embeddings: FakeEmbeddings
) -> None:
    embeddings.error = AppError("Wrong model.")
    old_id = upload(client, "Pump SOP.txt", OLD_RULE)
    embeddings.error = None
    upload(client, "Pump SOP.txt", NEW_RULE)

    client.post(f"{DOCUMENTS}/{old_id}/retry")

    assert get(client, old_id)["status"] == "superseded"
    assert search(client) == [NEW_RULE.decode()]


def test_an_old_version_can_be_restored_by_uploading_it(client: TestClient) -> None:
    upload(client, "Pump SOP.txt", OLD_RULE)
    upload(client, "Pump SOP.txt", NEW_RULE)

    restored = get(client, upload(client, "Pump SOP.txt", OLD_RULE))

    assert (restored["version"], restored["status"]) == (3, "ready")
    assert search(client) == [OLD_RULE.decode()]


def test_versions_of_other_tenants_are_independent(client: TestClient, settings: Settings) -> None:
    old_id = upload(client, "Pump SOP.txt", OLD_RULE)
    token = client.headers["Authorization"]
    sign_in(client, settings, tenant_id="plant-b", email="b@example.com")
    assert get(client, upload(client, "Pump SOP.txt", NEW_RULE))["version"] == 1

    client.headers["Authorization"] = token
    assert get(client, old_id)["status"] == "ready"


# --- The real queue ---


def test_unavailable_queue_is_reported_and_the_upload_is_kept(settings: Settings) -> None:
    # Nothing listens on port 9.
    settings.redis_url = "redis://127.0.0.1:9/0"
    settings.queue = QueueSettings(mode="celery")
    resources = _create_resources(settings)
    with TestClient(create_app(settings, resources)) as client:
        sign_in(client, settings)

        response = client.post(f"{DOCUMENTS}/upload", files={"file": ("pump.txt", OLD_RULE)})

        assert response.json()["error"]["code"] == "queue_unavailable"
        [document] = client.get(DOCUMENTS).json()["items"]
        assert (document["status"], document["error_message"]) == (
            "failed",
            "The job queue is not available right now.",
        )


@pytest.fixture
def queue_settings(settings: Settings, redis_url: str) -> Any:  # noqa: ANN401
    """A queue of its own in the developer's Redis, which is removed afterwards."""
    connection = redis.Redis.from_url(redis_url)
    name = f"test-{uuid4()}"
    settings.redis_url = redis_url
    settings.queue = QueueSettings(mode="celery", name=name, retry_delay_seconds=0)
    yield settings
    connection.delete(name, *connection.keys(f"_kombu.*{name}*"))
    connection.close()


def _create_resources(settings: Settings, embeddings: FakeEmbeddings | None = None) -> Resources:
    from app.models.base import Base

    engine = create_engine(settings.sqlalchemy_url.replace("+aiosqlite", ""))
    Base.metadata.create_all(engine)
    engine.dispose()
    return create_resources(
        settings,
        chat=FakeChat(),
        embeddings=embeddings or FakeEmbeddings(),
        reranker=FakeReranker(),
    )


def test_a_worker_processes_uploads_and_lost_jobs(
    queue_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    celery = create_celery(queue_settings)
    # The worker runs in a thread of this process, where Celery only knows the default app.
    celery.set_default()
    embeddings = FakeEmbeddings()
    # Also shows that a retry really goes through the queue.
    fail_times(embeddings, monkeypatch, 1)
    runtime = WorkerRuntime(lambda: _create_resources(queue_settings, embeddings))
    register_jobs(celery, queue_settings, runtime)

    with TestClient(create_app(queue_settings, _create_resources(queue_settings))) as client:
        sign_in(client, queue_settings)
        # Without a worker, the upload is accepted and waits.
        document_id = upload(client, "pump.txt", OLD_RULE)
        assert get(client, document_id)["status"] == "pending"

        with start_worker(celery, pool="solo", perform_ping_check=False, shutdown_timeout=20):
            assert _wait_until_finished(client, document_id) == "ready"

            execute(
                queue_settings,
                "UPDATE documents SET status = 'pending', "
                "status_changed_at = '2026-01-01 00:00:00.000000'",
            )
            count = in_app(client, lambda: requeue_stuck_jobs(celery, queue_settings))
            assert count == 1
            assert _wait_until_finished(client, document_id) == "ready"
    runtime.close()


def _wait_until_finished(client: TestClient, document_id: str) -> str:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        status = get(client, document_id)["status"]
        if status in ("ready", "failed"):
            return str(status)
        time.sleep(0.1)
    return "timeout"
