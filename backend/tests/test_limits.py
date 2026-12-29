"""Rate limits, token budgets and the counters below them."""

import asyncio
from collections.abc import AsyncIterator
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.ai.interfaces import Prompt
from app.config.limits import LimitSettings
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.core.request_context import tenant_id_var
from app.core.resources import Resources
from app.limits import counters
from app.limits.counters import Count, MemoryCounter, RedisCounter
from app.limits.token_budget import BudgetedChat
from tests.conftest import PASSWORD, sign_in, upload
from tests.fakes import FakeChat

LOGIN = "/api/v1/auth/login"


def log_in(client: TestClient, email: str, password: str = "wrong") -> int:  # noqa: S107
    response = client.post(LOGIN, json={"email": email, "password": password})
    return response.status_code


def test_a_counter_starts_again_after_its_window(monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1000.0
    monkeypatch.setattr(counters, "time", SimpleNamespace(monotonic=lambda: now))

    async def run() -> None:
        nonlocal now
        counter = MemoryCounter()
        assert await counter.add("a", 2, window_seconds=60) == Count(2, 60)
        now += 50
        # Later requests do not extend the window.
        assert await counter.add("a", 1, window_seconds=60) == Count(3, 10)
        assert (await counter.add("b", 1, window_seconds=60)).total == 1
        now += 10
        assert await counter.add("a", 1, window_seconds=60) == Count(1, 60)

    asyncio.run(run())


def test_redis_shares_counters_between_processes(redis_url: str) -> None:
    async def run() -> None:
        first, second = RedisCounter(redis_url), RedisCounter(redis_url)
        key = f"test:{uuid4()}"
        try:
            await asyncio.gather(*(first.add(key, 1, window_seconds=30) for _ in range(20)))
            count = await second.add(key, 5, window_seconds=300)
            assert count.total == 25
            assert count.seconds_left <= 30
        finally:
            await second.reset(key)
        assert (await first.add(key, 1, window_seconds=1)).total == 1
        await first.reset(key)
        await first.close()
        await second.close()

    asyncio.run(run())


def test_limits_still_work_without_redis() -> None:
    async def run() -> list[int]:
        counter = RedisCounter("redis://127.0.0.1:9/0")
        totals = [(await counter.add("a", 1, window_seconds=60)).total for _ in range(3)]
        await counter.close()
        return totals

    assert asyncio.run(run()) == [1, 2, 3]


def test_guessing_a_password_is_stopped(client: TestClient) -> None:
    assert [log_in(client, "admin@example.com") for _ in range(6)] == [401] * 5 + [429]

    # Not even the right password helps now, otherwise an attacker could simply continue.
    response = client.post(LOGIN, json={"email": " ADMIN@example.com", "password": PASSWORD})
    assert response.status_code == 429
    assert 0 < int(response.headers["Retry-After"]) <= 900
    assert response.json()["error"]["code"] == "too_many_requests"
    # Other people are not affected, and neither is somebody who is already signed in.
    assert log_in(client, "other@example.com") == 401
    assert client.get("/api/v1/auth/me").status_code == 200


def test_a_successful_sign_in_forgets_typing_errors(client: TestClient) -> None:
    for _ in range(2):
        assert [log_in(client, "admin@example.com") for _ in range(4)] == [401] * 4
        assert log_in(client, "admin@example.com", PASSWORD) == 200


def test_one_computer_cannot_try_many_accounts(client: TestClient, settings: Settings) -> None:
    settings.limits.login_attempts_total = 3

    results = [log_in(client, f"user{number}@example.com") for number in range(4)]

    assert results == [401, 401, 401, 429]


def test_questions_are_limited_per_user(client: TestClient, settings: Settings) -> None:
    settings.limits.ai_requests_per_minute = 2

    def ask(path: str = "/api/v1/search") -> int:
        return client.post(path, json={"question": "pump"}).status_code

    assert [ask(), ask("/api/v1/chat"), ask(), ask("/api/v1/agents/runs")] == [200, 200, 429, 429]
    sign_in(client, settings, email="second@example.com")
    assert ask() == 200


def test_uploads_are_limited(client: TestClient, settings: Settings) -> None:
    settings.limits.uploads_per_minute = 1
    upload(client, "a.txt", b"Pump P-1")

    response = client.post("/api/v1/documents/upload", files={"file": ("b.txt", b"Pump P-2")})

    assert response.status_code == 429
    assert client.get("/api/v1/documents").json()["total"] == 1


def test_the_token_budget_belongs_to_a_tenant(
    client: TestClient, settings: Settings, chat: FakeChat
) -> None:
    settings.limits.daily_tokens = 1000
    # The rules alone are longer than this, so the budget is used up after one or two questions.
    question = {"question": "Why did the pump fail? " * 50}
    upload(client, "a.txt", b"Why did the pump P-1 fail? The filter was clogged.")

    responses = [client.post("/api/v1/chat", json=question) for _ in range(3)]

    assert responses[0].status_code == 200
    assert responses[-1].status_code == 429
    assert responses[-1].json()["error"]["code"] == "token_budget_used"
    assert len(chat.prompts) < 3

    sign_in(client, settings, tenant_id="plant-b", email="b@example.com")
    upload(client, "a.txt", b"Why did the pump P-1 fail? The filter was clogged.")
    assert client.post("/api/v1/chat", json=question).status_code == 200


def test_a_prompt_that_is_too_long_never_reaches_the_model(resources: Resources) -> None:
    chat = FakeChat()
    limited = BudgetedChat(chat, resources.counter, LimitSettings(max_prompt_tokens=1000))

    with pytest.raises(AppError) as error:
        asyncio.run(limited.generate(Prompt(system="Rules", user="a" * 4000)))

    assert error.value.code == "prompt_too_long"
    assert chat.prompts == []


def test_a_cancelled_answer_is_still_counted() -> None:
    async def run() -> int:
        counter = MemoryCounter()
        chat = BudgetedChat(FakeChat(), counter, LimitSettings(daily_tokens=1000))
        tenant_id_var.set("plant-a")
        stream: AsyncIterator[str] = chat.stream(Prompt(system="", user="Question"))
        await anext(stream)
        await stream.aclose()  # type: ignore[attr-defined]
        return (await counter.add("tokens:plant-a", 0, window_seconds=60)).total

    # 3 tokens for the question and at least 1 for the first word.
    assert asyncio.run(run()) > 3
