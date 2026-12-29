"""The DeepInfra client against a local server that imitates its API."""

import asyncio
import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest

from app.ai.factory import create_chat_provider, create_embedding_provider
from app.ai.interfaces import Prompt
from app.config.settings import Settings
from app.core.exceptions import AppError

PROMPT = Prompt(system="Rules", user="Question")


class FakeDeepInfra(ThreadingHTTPServer):
    status = 200

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), FakeDeepInfraHandler)
        self.requests: list[tuple[str, dict[str, Any], str | None]] = []
        self.answer = ["Hello", " world"]
        # Clear it to let every request wait.
        self.may_answer = threading.Event()
        self.may_answer.set()


class FakeDeepInfraHandler(BaseHTTPRequestHandler):
    server: FakeDeepInfra

    def do_POST(self) -> None:  # noqa: N802 - the name is required by http.server
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append((self.path, body, self.headers["Authorization"]))
        self.server.may_answer.wait(timeout=60)
        if self.server.status != 200:
            self._send("application/json", json.dumps({"error": {"message": "failed"}}))
        elif self.path.endswith("/embeddings"):
            data = [
                {"object": "embedding", "index": index, "embedding": [float(len(text)), 1.0]}
                for index, text in enumerate(body["input"])
            ]
            usage = {"prompt_tokens": 1, "total_tokens": 1}
            answer = {"object": "list", "model": body["model"], "data": data, "usage": usage}
            self._send("application/json", json.dumps(answer))
        elif body.get("stream"):
            events = [json.dumps(_completion("delta", text)) for text in self.server.answer]
            stream = "".join(f"data: {event}\n\n" for event in [*events, "[DONE]"])
            self._send("text/event-stream", stream)
        else:
            self._send(
                "application/json", json.dumps(_completion("message", "".join(self.server.answer)))
            )

    def _send(self, content_type: str, text: str) -> None:
        content = text.encode()
        self.send_response(self.server.status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the test output clean."""


def _completion(kind: str, text: str) -> dict[str, Any]:
    choice = {"index": 0, kind: {"role": "assistant", "content": text}, "finish_reason": None}
    return {"id": "1", "object": "chat.completion", "created": 1, "model": "m", "choices": [choice]}


@pytest.fixture
def server() -> Iterator[FakeDeepInfra]:
    with FakeDeepInfra() as fake:
        threading.Thread(target=fake.serve_forever, daemon=True).start()
        yield fake
        fake.shutdown()


@pytest.fixture
def deepinfra_settings(server: FakeDeepInfra) -> Settings:
    return Settings(
        _env_file=None,
        deepinfra_api_key="test-key",
        deepinfra_base_url=f"http://127.0.0.1:{server.server_port}/v1/openai",
        deepinfra_model="test/chat-model",
        deepinfra_embedding_model="test/embedding-model",
    )


def test_chat_sends_the_configured_model_and_key(
    server: FakeDeepInfra, deepinfra_settings: Settings
) -> None:
    answer = asyncio.run(create_chat_provider(deepinfra_settings).generate(PROMPT))

    assert answer == "Hello world"
    path, body, authorization = server.requests[0]
    assert path == "/v1/openai/chat/completions"
    assert authorization == "Bearer test-key"
    assert body["model"] == "test/chat-model"
    assert body["max_tokens"] == deepinfra_settings.llm_max_tokens
    assert [message["role"] for message in body["messages"]] == ["system", "user"]


def test_the_provider_enforces_the_format_of_data(
    server: FakeDeepInfra, deepinfra_settings: Settings
) -> None:
    schema = {"type": "object", "properties": {"machine": {"type": "string"}}}
    chat = create_chat_provider(deepinfra_settings)

    asyncio.run(chat.generate(Prompt(system="Rules", user="Question", json_schema=schema)))
    asyncio.run(chat.generate(PROMPT))

    data, text = (body for _, body, _ in server.requests)
    assert data["response_format"]["type"] == "json_schema"
    assert data["response_format"]["json_schema"]["schema"] == schema
    assert data["max_tokens"] == deepinfra_settings.llm_max_tokens
    assert "response_format" not in text


def test_chat_can_be_streamed(server: FakeDeepInfra, deepinfra_settings: Settings) -> None:
    async def collect() -> list[str]:
        return [text async for text in create_chat_provider(deepinfra_settings).stream(PROMPT)]

    assert asyncio.run(collect()) == ["Hello", " world"]


def test_embeddings_are_sent_as_text_in_batches(
    server: FakeDeepInfra, deepinfra_settings: Settings
) -> None:
    texts = ["a" * length for length in range(1, 101)]

    vectors = asyncio.run(create_embedding_provider(deepinfra_settings).embed_documents(texts))

    # The fake uses the text length as the first number, which proves the order is kept.
    assert [vector[0] / vector[1] for vector in vectors] == [float(len(text)) for text in texts]
    assert len(server.requests) == 2
    assert server.requests[0][1]["model"] == "test/embedding-model"
    assert server.requests[0][1]["input"][0] == "a"


@pytest.mark.parametrize(
    ("status", "code"),
    [(401, "ai_provider_auth_failed"), (404, "ai_model_not_found")],
)
def test_provider_errors_are_translated(
    server: FakeDeepInfra, deepinfra_settings: Settings, status: int, code: str
) -> None:
    server.status = status

    with pytest.raises(AppError) as error:
        asyncio.run(create_chat_provider(deepinfra_settings).generate(PROMPT))

    assert error.value.code == code


def test_unreachable_provider_is_reported(deepinfra_settings: Settings) -> None:
    # Port 9 is reserved and has no server.
    settings = deepinfra_settings.model_copy(update={"deepinfra_base_url": "http://127.0.0.1:9"})

    with pytest.raises(AppError) as error:
        asyncio.run(create_embedding_provider(settings).embed_query("text"))

    assert error.value.code in {"ai_provider_unavailable", "ai_provider_timeout"}


def test_missing_configuration_explains_what_to_set() -> None:
    provider = create_chat_provider(Settings(_env_file=None, deepinfra_api_key=None))

    with pytest.raises(AppError, match="DEEPINFRA_API_KEY and DEEPINFRA_MODEL"):
        asyncio.run(provider.generate(PROMPT))
