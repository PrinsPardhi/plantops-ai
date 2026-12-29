"""The whole backend as it runs in production: separate processes and real services.

The API and the worker are started like on a server, with PostgreSQL, Redis and Qdrant. Only the AI
provider is a local imitation. Everything gets a database, a queue and a collection of its own,
which are removed at the end.
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import pytest
import redis
from pydantic import SecretStr
from sqlalchemy import make_url, text
from sqlalchemy.ext.asyncio import create_async_engine

from app.auth.create_admin import create_admin
from app.auth.permissions import Role
from app.config.settings import Settings
from app.schemas.user import CreateUserRequest
from tests.conftest import PASSWORD
from tests.test_deepinfra import FakeDeepInfra

BACKEND = Path(__file__).parents[1]
API = [sys.executable, "-m", "uvicorn", "app.main:app", "--port"]
WORKER = [sys.executable, "-m", "celery", "-A", "app.jobs.worker", "worker", "--pool=solo"]
JOB_TIMEOUT_SECONDS = 5
REPORT = b"Machine EL-8 overheated because the coolant filter was clogged."
QUESTION = "Why did machine EL-8 overheat?"


class Stack:
    """Starts and stops the processes of one test."""

    def __init__(self, environment: dict[str, str], port: int, log_folder: Path) -> None:
        self._environment = environment
        self._port = port
        self._log_folder = log_folder
        self._processes: list[subprocess.Popen[bytes]] = []
        self.http = httpx2.Client(base_url=f"http://127.0.0.1:{port}/api/v1", timeout=30)

    def start(self, command: list[str]) -> subprocess.Popen[bytes]:
        # A file, because a full pipe would stop the process.
        with (self._log_folder / f"{len(self._processes)}.log").open("wb") as log:
            process = subprocess.Popen(  # noqa: S603 - fixed commands
                command, cwd=BACKEND, env=self._environment, stdout=log, stderr=log
            )
        self._processes.append(process)
        return process

    def start_api(self) -> subprocess.Popen[bytes]:
        process = self.start([*API, str(self._port)])
        self.wait_for(self._is_ready)
        return process

    def sign_in(self, email: str) -> None:
        body = {"email": email, "password": PASSWORD}
        token = self.http.post("/auth/login", json=body).raise_for_status().json()["access_token"]
        self.http.headers["Authorization"] = f"Bearer {token}"

    def upload(self, name: str, content: bytes) -> str:
        response = self.http.post("/documents/upload", files={"file": (name, content)})
        return str(response.raise_for_status().json()["id"])

    def status(self, document_id: str) -> str:
        return str(self.http.get(f"/documents/{document_id}").json()["status"])

    def search(self) -> list[str]:
        response = self.http.post("/search", json={"question": QUESTION}).raise_for_status()
        return [result["text"] for result in response.json()["results"]]

    def wait_for(self, is_done: Callable[[], bool], seconds: float = 60) -> None:
        deadline = time.monotonic() + seconds
        while not is_done():
            if time.monotonic() > deadline:
                logs = [file.read_text(errors="replace") for file in self._log_folder.iterdir()]
                pytest.fail("Timeout. Logs:\n" + "\n---\n".join(log[-3000:] for log in logs))
            time.sleep(0.2)

    def close(self) -> None:
        self.http.close()
        for process in self._processes:
            process.kill()
            process.wait()

    def _is_ready(self) -> bool:
        with suppress(httpx2.TransportError):
            return self.http.get("/ready").status_code == 200
        return False


@pytest.fixture
def provider() -> Iterator[FakeDeepInfra]:
    with FakeDeepInfra() as fake:
        fake.answer = ["The coolant filter", " was clogged [1]."]
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        yield fake
        fake.may_answer.set()
        fake.shutdown()


@pytest.fixture
def stack(
    postgres_settings: Settings, redis_url: str, provider: FakeDeepInfra, tmp_path: Path
) -> Iterator[Stack]:
    real = postgres_settings
    _require_qdrant(real.qdrant_url)
    name = f"e2e_{uuid4().hex[:12]}"
    database_url = make_url(real.sqlalchemy_url).set(database=name)
    environment = os.environ | {
        "PLANTOPS_ENVIRONMENT": "test",
        "PLANTOPS_DATABASE_URL": database_url.render_as_string(hide_password=False),
        "PLANTOPS_REDIS_URL": redis_url,
        "PLANTOPS_QDRANT_URL": real.qdrant_url,
        "PLANTOPS_QDRANT_COLLECTION": name,
        "PLANTOPS_QUEUE__MODE": "celery",
        "PLANTOPS_QUEUE__NAME": name,
        "PLANTOPS_QUEUE__RETRY_DELAY_SECONDS": "0",
        "PLANTOPS_QUEUE__JOB_TIMEOUT_SECONDS": str(JOB_TIMEOUT_SECONDS),
        "PLANTOPS_AUTH__JWT_SECRET": "only-for-tests-" * 3,
        "PLANTOPS_GRAPH__ENABLED": "false",
        "PLANTOPS_OBSERVABILITY__METRICS_ENABLED": "false",
        # Needs no downloaded model.
        "PLANTOPS_RETRIEVAL__STRATEGY": "hybrid",
        "PLANTOPS_EMBEDDING_PROVIDER": "deepinfra",
        "DEEPINFRA_API_KEY": "test-key",
        "DEEPINFRA_BASE_URL": f"http://127.0.0.1:{provider.server_port}/v1/openai",
        "DEEPINFRA_MODEL": "test/chat",
    }
    asyncio.run(_execute(real, f'CREATE DATABASE "{name}"'))
    stack = Stack(environment, _find_free_port(), tmp_path)
    try:
        assert stack.start([sys.executable, "-m", "alembic", "upgrade", "head"]).wait(60) == 0
        settings = real.model_copy(update={"database_url": environment["PLANTOPS_DATABASE_URL"]})
        for tenant in ("plant-a", "plant-b"):
            user = CreateUserRequest(
                email=f"{tenant}@example.com", password=SecretStr(PASSWORD), role=Role.ADMIN
            )
            asyncio.run(create_admin(settings, tenant, user))
        yield stack
    finally:
        stack.close()
        asyncio.run(_execute(real, f'DROP DATABASE "{name}" WITH (FORCE)'))
        _remove_collections(real.qdrant_url, name)
        _remove_queue(redis_url, name)


def test_from_sign_in_to_deletion(stack: Stack) -> None:
    stack.start_api()
    assert stack.http.get("/documents").status_code == 401
    stack.sign_in("plant-a@example.com")

    # Without a worker, the upload is accepted and waits.
    document_id = stack.upload("EL-8.txt", REPORT)
    assert stack.status(document_id) == "pending"
    stack.start(WORKER)
    stack.wait_for(lambda: stack.status(document_id) == "ready")

    events = _ask(stack)
    assert [event["type"] for event in events] == ["trace", "token", "token", "done"]
    response = events[-1]["response"]
    assert response["grounded"] is True
    assert response["citations"][0]["file_name"] == "EL-8.txt"

    owner = stack.http.headers["Authorization"]
    stack.sign_in("plant-b@example.com")
    assert stack.search() == []
    assert stack.http.get(f"/documents/{document_id}").status_code == 404
    assert stack.http.delete(f"/documents/{document_id}").status_code == 404

    stack.http.headers["Authorization"] = owner
    assert len(stack.search()) == 1
    assert stack.http.delete(f"/documents/{document_id}").status_code == 204
    assert stack.search() == []


def test_nothing_is_lost_when_both_processes_crash(stack: Stack, provider: FakeDeepInfra) -> None:
    api = stack.start_api()
    stack.sign_in("plant-a@example.com")
    worker = stack.start(WORKER)
    # The worker now waits for the AI provider in the middle of a document.
    provider.may_answer.clear()
    document_id = stack.upload("EL-8.txt", REPORT)
    stack.wait_for(lambda: stack.status(document_id) == "processing")

    for process in (worker, api):
        process.kill()  # No chance to clean up, like after a power failure.
        process.wait()
    provider.may_answer.set()
    stack.start_api()
    # The sign-in is still valid, and nobody believes that the document is finished.
    assert stack.status(document_id) in ("pending", "processing")
    assert stack.search() == []

    # A job counts as lost after twice its time limit. A starting worker looks for such jobs.
    time.sleep(2 * JOB_TIMEOUT_SECONDS + 1)
    stack.start(WORKER)
    stack.wait_for(lambda: stack.status(document_id) == "ready")
    assert stack.search() == [REPORT.decode()]


def _ask(stack: Stack) -> list[dict[str, Any]]:
    response = stack.http.post("/chat/stream", json={"question": QUESTION}).raise_for_status()
    lines = response.text.splitlines()
    return [json.loads(line.removeprefix("data:")) for line in lines if line.startswith("data:")]


async def _execute(settings: Settings, statement: str) -> None:
    # Databases cannot be created inside a transaction.
    engine = create_async_engine(settings.sqlalchemy_url, isolation_level="AUTOCOMMIT")
    async with engine.connect() as connection:
        await connection.execute(text(statement))
    await engine.dispose()


def _require_qdrant(url: str) -> None:
    try:
        httpx2.get(f"{url}/readyz", timeout=5).raise_for_status()
    except httpx2.HTTPError:
        if os.environ.get("REQUIRE_SERVICES"):
            raise
        pytest.skip("Qdrant is not running")


def _remove_collections(url: str, prefix: str) -> None:
    for collection in httpx2.get(f"{url}/collections").json()["result"]["collections"]:
        if collection["name"].startswith(prefix):
            httpx2.delete(f"{url}/collections/{collection['name']}").raise_for_status()


def _remove_queue(url: str, name: str) -> None:
    with redis.Redis.from_url(url) as connection:
        # All queues share this list. A killed worker leaves its job there, and any other worker
        # would put it back into our queue later.
        for tag, job in connection.hscan_iter("unacked"):
            if name.encode() in job:
                connection.zrem("unacked_index", tag)
                connection.hdel("unacked", tag)
        connection.delete(name, *connection.keys(f"_kombu.*{name}*"))


def _find_free_port() -> int:
    with socket.socket() as connection:
        connection.bind(("127.0.0.1", 0))
        return int(connection.getsockname()[1])
