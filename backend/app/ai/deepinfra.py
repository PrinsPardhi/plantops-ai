"""DeepInfra provider.

DeepInfra offers an OpenAI-compatible API, so LangChain's OpenAI classes work with it once
they point to a different base URL.
"""

import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from typing import Any

import openai
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI, OpenAIEmbeddings
from pydantic import SecretStr

from app.ai.interfaces import Prompt
from app.core.exceptions import AppError
from app.observability.generations import Generation, GenerationRecorder
from app.observability.tracing import mark_failed, tracer

logger = logging.getLogger(__name__)

EMBEDDING_BATCH_SIZE = 64


class DeepInfraChat:
    """Implements ChatProvider."""

    def __init__(
        self,
        *,
        api_key: SecretStr,
        base_url: str,
        model: str,
        timeout_seconds: float,
        max_tokens: int,
        max_retries: int,
        recorder: GenerationRecorder,
    ) -> None:
        self._name = model
        self._recorder = recorder
        self._model = ChatOpenAI(
            api_key=api_key,
            base_url=base_url,
            model=model,
            timeout=timeout_seconds,
            max_retries=max_retries,
            # Also report the number of tokens at the end of a streamed answer.
            stream_usage=True,
            # Stay close to the sources instead of being creative.
            temperature=0,
            # Sent as is, because LangChain would rename it to a newer OpenAI-only parameter.
            extra_body={"max_tokens": max_tokens},
        )

    async def generate(self, prompt: Prompt) -> str:
        with self._recorder.record(prompt, model=self._name) as generation, _translate_errors():
            message = await self._model.ainvoke(_to_messages(prompt), **_get_format(prompt))
            _save_usage(generation, message)
            generation.output = str(message.text)
            return generation.output

    async def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        with self._recorder.record(prompt, model=self._name) as generation, _translate_errors():
            async for chunk in self._model.astream(_to_messages(prompt)):
                _save_usage(generation, chunk)
                if chunk.text:
                    generation.output += str(chunk.text)
                    yield str(chunk.text)


class DeepInfraEmbeddings:
    """Implements EmbeddingProvider."""

    def __init__(
        self, *, api_key: SecretStr, base_url: str, model: str, timeout_seconds: float
    ) -> None:
        self._model = OpenAIEmbeddings(
            openai_api_key=api_key,
            openai_api_base=base_url,
            model=model,
            request_timeout=timeout_seconds,
            max_retries=2,
            chunk_size=EMBEDDING_BATCH_SIZE,
            # Otherwise LangChain sends OpenAI token numbers, which other models misread.
            check_embedding_ctx_length=False,
            model_kwargs={"encoding_format": "float"},
        )

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        with _embedding_span(), _translate_errors():
            return await self._model.aembed_documents(texts)

    async def embed_query(self, text: str) -> list[float]:
        with _embedding_span(), _translate_errors():
            return await self._model.aembed_query(text)


def _to_messages(prompt: Prompt) -> list[BaseMessage]:
    return [SystemMessage(prompt.system), HumanMessage(prompt.user)]


def _get_format(prompt: Prompt) -> dict[str, Any]:
    """Models sometimes ignore a format that is only described in the text."""
    if prompt.json_schema is None:
        return {}
    schema = {"name": "reply", "schema": prompt.json_schema}
    return {"response_format": {"type": "json_schema", "json_schema": schema}}


def _save_usage(generation: Generation, message: BaseMessage) -> None:
    # A stream reports it once, in a chunk without text.
    if isinstance(message, AIMessage) and message.usage_metadata:
        generation.input_tokens = message.usage_metadata["input_tokens"]
        generation.output_tokens = message.usage_metadata["output_tokens"]


@contextmanager
def _embedding_span() -> Iterator[None]:
    with tracer.start_as_current_span(
        "llm.embedding",
        attributes={"langfuse.observation.type": "embedding"},
        record_exception=False,
        set_status_on_exception=False,
    ):
        try:
            yield
        except AppError as error:
            mark_failed(error)
            raise


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Turn provider errors into AppErrors, so the rest of the app never sees OpenAI classes."""
    try:
        yield
    except openai.OpenAIError as error:
        # Only the type is logged: provider messages can repeat parts of the prompt.
        logger.warning(
            "AI provider call failed", extra={"context": {"error": type(error).__name__}}
        )
        raise _to_app_error(error) from error


def _to_app_error(error: openai.OpenAIError) -> AppError:
    # APITimeoutError is a kind of APIConnectionError, so it has to be checked first.
    if isinstance(error, openai.APITimeoutError):
        return AppError(
            "The AI provider took too long to respond. Try again.",
            code="ai_provider_timeout",
            status_code=504,
        )
    if isinstance(error, openai.AuthenticationError | openai.PermissionDeniedError):
        return AppError(
            "The AI provider rejected the API key. Check DEEPINFRA_API_KEY.",
            code="ai_provider_auth_failed",
            status_code=502,
        )
    if isinstance(error, openai.NotFoundError):
        return AppError(
            "The AI provider does not know the configured model.",
            code="ai_model_not_found",
            status_code=502,
        )
    if isinstance(error, openai.RateLimitError):
        return AppError(
            "The AI provider is receiving too many requests. Try again in a moment.",
            code="ai_provider_rate_limited",
            status_code=503,
        )
    return AppError(
        "The AI provider is not available right now.",
        code="ai_provider_unavailable",
        status_code=502,
    )
