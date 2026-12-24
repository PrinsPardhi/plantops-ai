"""The parts around the cross-encoder. The real model runs in the benchmark."""

from pathlib import Path
from typing import Any

import pytest

from app.retrieval.reranker import CrossEncoderReranker, RerankerUnavailableError

pytestmark = pytest.mark.anyio


class FakeModel:
    def rerank(self, question: str, texts: list[str]) -> list[int]:
        return [len(text) for text in texts]


async def test_scores_keep_the_order_of_the_texts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    reranker = CrossEncoderReranker("fake", cache_folder=tmp_path)
    monkeypatch.setattr(reranker, "_load", FakeModel)

    assert await reranker.score("question", ["long text", "short"]) == [9.0, 5.0]


async def test_a_model_that_cannot_load_is_only_tried_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts = []

    def fail() -> Any:  # noqa: ANN401 - never returns
        attempts.append(1)
        raise OSError("no internet")

    reranker = CrossEncoderReranker("fake", cache_folder=tmp_path)
    monkeypatch.setattr(reranker, "_load", fail)

    for _ in range(2):
        with pytest.raises(RerankerUnavailableError):
            await reranker.score("question", ["text"])
    assert len(attempts) == 1
