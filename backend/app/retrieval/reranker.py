"""Reranking with a cross-encoder.

Search compares a question vector with chunk vectors that were calculated separately. A
cross-encoder reads question and chunk together, which is far more precise but too slow for
all documents. So search finds candidates, and the cross-encoder sorts them.
"""

import asyncio
import logging
from pathlib import Path

from fastembed.common.model_description import ModelSource
from fastembed.rerank.cross_encoder import TextCrossEncoder

from app.core.exceptions import AppError

logger = logging.getLogger(__name__)


class RerankerUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            "The reranker is not available.", code="reranker_unavailable", status_code=503
        )


class CrossEncoderReranker:
    """Implements Reranker. Runs on the CPU of this machine.

    The first use downloads the model (about 90 MB) from Hugging Face.
    """

    def __init__(self, model: str, *, cache_folder: Path) -> None:
        self._model_name = model
        self._cache_folder = cache_folder
        self._model: TextCrossEncoder | None = None
        self._load_failed = False
        self._lock = asyncio.Lock()

    async def score(self, question: str, texts: list[str]) -> list[float]:
        """Return scores without fixed limits: above 0 is usually relevant."""
        try:
            model = await self._get_model()
            # The calculation blocks, so it runs in a thread.
            return await asyncio.to_thread(
                lambda: [float(score) for score in model.rerank(question, texts)]
            )
        except RerankerUnavailableError:
            raise
        except Exception as error:
            logger.exception("Reranking failed")
            raise RerankerUnavailableError from error

    async def _get_model(self) -> TextCrossEncoder:
        # The lock stops simultaneous questions from loading the model twice.
        async with self._lock:
            if self._load_failed:
                # Trying again for every question would make each of them slow.
                raise RerankerUnavailableError
            if self._model is None:
                try:
                    self._model = await asyncio.to_thread(self._load)
                except Exception:
                    self._load_failed = True
                    logger.error("The reranker stays disabled until the backend is restarted")
                    raise
            return self._model

    def _load(self) -> TextCrossEncoder:
        supported = {model["model"] for model in TextCrossEncoder.list_supported_models()}
        if self._model_name not in supported:
            # Works for every Hugging Face model that includes an ONNX version.
            TextCrossEncoder.add_custom_model(
                self._model_name,
                sources=ModelSource(hf=self._model_name),
                model_file="onnx/model.onnx",
            )
        return TextCrossEncoder(self._model_name, cache_dir=str(self._cache_folder))
