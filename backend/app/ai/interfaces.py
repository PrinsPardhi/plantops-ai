"""What the application needs from an AI provider.

These are Protocols: any class with matching methods fits, without inheriting from them.
Chat and embeddings are separate because they are different kinds of models, and because
they may come from different providers.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Prompt:
    """``system`` holds our rules; ``user`` holds the question and the retrieved text."""

    system: str
    user: str


class ChatProvider(Protocol):
    """Writes text with a large language model."""

    async def generate(self, prompt: Prompt) -> str:
        """Return the complete answer."""
        ...

    def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        """Yield the answer in pieces while the model is writing it."""
        ...


class EmbeddingProvider(Protocol):
    """Turns text into vectors, so that texts with similar meaning are close together."""

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per text, in the same order."""
        ...

    async def embed_query(self, text: str) -> list[float]: ...
