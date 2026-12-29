"""Creates the AI providers chosen in the settings."""

from collections.abc import AsyncIterator

from app.ai.deepinfra import DeepInfraChat, DeepInfraEmbeddings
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
            return DeepInfraChat(
                api_key=settings.deepinfra_api_key,
                base_url=settings.deepinfra_base_url,
                model=settings.deepinfra_model,
                timeout_seconds=settings.ai_timeout_seconds,
                max_tokens=settings.llm_max_tokens,
                recorder=GenerationRecorder(settings.observability),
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
