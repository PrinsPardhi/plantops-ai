"""Embeddings calculated on this machine, without an API key or costs."""

import asyncio
from functools import cached_property
from pathlib import Path

from fastembed import TextEmbedding


class LocalEmbeddings:
    """Implements EmbeddingProvider. The first use downloads the model from Hugging Face.

    fastembed runs the models without PyTorch, which would need several hundred megabytes.
    """

    def __init__(self, model: str, *, cache_folder: Path) -> None:
        self._model_name = model
        self._cache_folder = cache_folder
        self._lock = asyncio.Lock()

    @cached_property
    def _model(self) -> TextEmbedding:
        return TextEmbedding(self._model_name, cache_dir=str(self._cache_folder))

    async def embed_documents(self, texts: list[str]) -> list[list[float]]:
        # The lock prevents loading the model twice and overloading the CPU.
        async with self._lock:
            return await asyncio.to_thread(self._embed, texts)

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_documents([text]))[0]

    def _embed(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self._model.embed(texts)]
