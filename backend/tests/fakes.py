"""Replacements for the external AI provider, so tests are fast, free and repeatable."""

import re
import zlib
from collections.abc import AsyncIterator

from app.ai.interfaces import Prompt
from app.core.exceptions import AppError

VECTOR_SIZE = 512


class FakeEmbeddings:
    """Counts words, so texts that share words really are more similar."""

    def __init__(self) -> None:
        self.error: AppError | None = None
        self.embedded_texts: list[str] = []

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if self.error:
            raise self.error
        self.embedded_texts += texts
        return [self._embed(text) for text in texts]

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text]))[0]

    def _embed(self, text: str) -> list[float]:
        vector = [0.0] * VECTOR_SIZE
        for word in re.findall(r"[a-z0-9-]{4,}", text.lower()):
            vector[zlib.crc32(word.encode()) % VECTOR_SIZE] += 1
        return vector


class FakeChat:
    """Returns a prepared answer and remembers the prompts it received."""

    def __init__(self) -> None:
        self.answer = "EL-8 overheated because the coolant filter was clogged [1]."
        self.error: AppError | None = None
        self.prompts: list[Prompt] = []

    async def generate(self, prompt: Prompt) -> str:
        return "".join([text async for text in self.stream(prompt)])

    async def stream(self, prompt: Prompt) -> AsyncIterator[str]:
        self.prompts.append(prompt)
        words = self.answer.split(" ")
        for position, word in enumerate(words):
            # Failing halfway is the difficult case: part of the answer is already sent.
            if self.error and position == len(words) // 2:
                raise self.error
            yield word if position == 0 else f" {word}"
