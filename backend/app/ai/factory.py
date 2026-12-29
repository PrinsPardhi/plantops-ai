"""Creates the AI providers chosen in the settings."""

from collections.abc import AsyncIterator

from pydantic import SecretStr

from app.ai.deepinfra import DeepInfraChat, DeepInfraEmbeddings
from app.ai.fallback import FallbackChat
from app.ai.interfaces import ChatProvider, EmbeddingProvider, Prompt
from app.ai.local import LocalEmbeddings
from app.config.settings import Settings
from app.core.exceptions import AppError
from app.observability.generations import GenerationRecorder


def create_chat_provider(settings: Settings) -> ChatProvider:
    match settings.llm_provider:
        case "deepinfra":
            if not settings.deepinfra_api_key or not settings.deepinfra_model:
                return UnconfiguredProvider("Set DEEPINFRA_API_KEY and DEEPINFRA_MODEL in .env.")
            fallback = _create_fallback(settings, settings.deepinfra_api_key)
            first = DeepInfraChat(
                api_key=settings.deepinfra_api_key,
                base_url=settings.deepinfra_base_url,
                model=settings.deepinfra_model,
                timeout_seconds=settings.ai_timeout_seconds,
                max_tokens=settings.llm_max_tokens,
                # The second model is a better next attempt than the same one again.
                max_retries=0 if fallback else 2,
                recorder=GenerationRecorder(settings.observability),
            )
            if fallback is None:
                return first
            return FallbackChat(first, fallback, pause_seconds=settings.llm_fallback.pause_seconds)


def _create_fallback(settings: Settings, first_api_key: SecretStr) -> ChatProvider | None:
    options = settings.llm_fallback
    if not options.model:
        return None
    if options.base_url and not options.api_key:
        # The key of one company must never be sent to another one.
        return UnconfiguredProvider("Set PLANTOPS_LLM_FALLBACK__API_KEY in .env.")
    return DeepInfraChat(
        api_key=options.api_key or first_api_key,
        base_url=options.base_url or settings.deepinfra_base_url,
        model=options.model,
        timeout_seconds=settings.ai_timeout_seconds,
        max_tokens=settings.llm_max_tokens,
        max_retries=2,
        # The configured prices belong to the first model, so no costs are reported here.
        recorder=GenerationRecorder(
            settings.observability.model_copy(
                update={"input_token_price": None, "output_token_price": None}
            )
        ),
    )


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    match settings.embedding_provider:
        case "deepinfra":
            if not settings.deepinfra_api_key or not settings.deepinfra_embedding_model:
                return UnconfiguredProvider(
                    "Set DEEPINFRA_API_KEY and DEEPINFRA_EMBEDDING_MODEL in .env."
                )
            return DeepInfraEmbeddings(
                api_key=settings.deepinfra_api_key,
                base_url=settings.deepinfra_base_url,
                model=settings.deepinfra_embedding_model,
                timeout_seconds=settings.ai_timeout_seconds,
            )
        case "local":
            return LocalEmbeddings(
                settings.local_embedding_model, cache_folder=settings.model_cache_folder
            )


class UnconfiguredProvider:
    """Stands in when settings are missing.

    The application still starts, and the user sees what to fix when an AI feature is used.
    """

    def __init__(self, instruction: str) -> None:
        self._error = AppError(
            f"The AI provider is not configured. {instruction}",
            code="ai_provider_not_configured",
            status_code=503,
        )

    async def generate(self, prompt: Prompt) -> str:
        raise self._error

    async def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        raise self._error
        yield  # Unreachable, but makes this an async generator like the real provider.

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        raise self._error

    async def embed_query(self, text: str) -> list[float]:
        raise self._error
