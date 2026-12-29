"""The second language model."""

import asyncio

import pytest
from pydantic import SecretStr

from app.ai.factory import create_chat_provider
from app.ai.fallback import FallbackChat
from app.ai.interfaces import Prompt
from app.config.llm_fallback import LlmFallbackSettings
from app.config.settings import Settings
from app.core.exceptions import AppError
from tests.fakes import FakeChat

PROMPT = Prompt(system="Rules", user="Question")
FAILURE = AppError("Failed", code="ai_provider_timeout", status_code=504)


class BrokenChat(FakeChat):
    """Fails before the first word."""

    def __init__(self) -> None:
        super().__init__()
        self.answer = "one"
        self.error = FAILURE


def create_working_chat() -> FakeChat:
    chat = FakeChat()
    chat.answer = "The second model answers"
    return chat


async def collect(chat: FallbackChat) -> str:
    return "".join([text async for text in chat.stream(PROMPT)])


def test_the_second_model_takes_over_and_the_first_one_gets_a_pause() -> None:
    first, second = BrokenChat(), create_working_chat()
    chat = FallbackChat(first, second, pause_seconds=60)

    assert asyncio.run(chat.generate(PROMPT)) == second.answer
    assert asyncio.run(collect(chat)) == second.answer
    assert len(first.prompts) == 1


def test_the_first_model_is_used_again_after_the_pause() -> None:
    first, second = BrokenChat(), create_working_chat()
    chat = FallbackChat(first, second, pause_seconds=0)
    assert asyncio.run(collect(chat)) == second.answer
    first.error = None

    assert asyncio.run(collect(chat)) == "one"


def test_an_answer_is_never_mixed_from_two_models() -> None:
    first, second = FakeChat(), create_working_chat()
    first.error = FAILURE  # Fails in the middle.
    chat = FallbackChat(first, second, pause_seconds=60)

    with pytest.raises(AppError):
        asyncio.run(collect(chat))

    assert second.prompts == []


def test_the_error_of_the_second_model_is_reported() -> None:
    chat = FallbackChat(BrokenChat(), BrokenChat(), pause_seconds=60)

    with pytest.raises(AppError) as error:
        asyncio.run(chat.generate(PROMPT))

    assert error.value.code == FAILURE.code


def test_a_key_is_never_sent_to_another_provider() -> None:
    settings = Settings(
        _env_file=None,
        deepinfra_api_key=SecretStr("first-key"),
        # Port 9 is reserved and has no server.
        deepinfra_base_url="http://127.0.0.1:9",
        deepinfra_model="first",
        llm_fallback=LlmFallbackSettings(model="second", base_url="http://127.0.0.1:9/other"),
    )

    with pytest.raises(AppError, match="PLANTOPS_LLM_FALLBACK__API_KEY"):
        asyncio.run(create_chat_provider(settings).generate(PROMPT))
