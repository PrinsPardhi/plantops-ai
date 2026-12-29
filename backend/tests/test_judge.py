"""The judge and the evaluation, with prepared replies. The real numbers need a real model."""

import asyncio
import json
from typing import Any
from uuid import uuid4

import pytest

from app.ai.interfaces import Prompt
from app.evaluation.agent_experiment import cited_relevant_files, to_examples
from app.evaluation.benchmark import load_dataset
from app.evaluation.evaluate import find_regressions
from app.evaluation.judge import AnswerJudge
from app.retrieval.types import ChunkRecord, RetrievedChunk, ScoreType
from tests.fakes import FakeChat, FakeEmbeddings

QUESTION = "Why did the machine overheat?"


class JudgeChat(FakeChat):
    def __init__(self, replies: dict[str, dict[str, Any]]) -> None:
        super().__init__()
        self.replies = replies

    async def generate(self, prompt: Prompt) -> str:
        self.prompts.append(prompt)
        return json.dumps(self.replies[prompt.name])


def chunk(text: str) -> RetrievedChunk:
    record = ChunkRecord(
        id=uuid4(),
        tenant_id="t",
        document_id=uuid4(),
        parent_id=uuid4(),
        file_name="a.txt",
        file_type="txt",
        chunk_index=0,
        location=None,
        text=text,
        context="",
    )
    return RetrievedChunk(record, {ScoreType.DENSE: 1.0})


def judge(answer: str, support: list[tuple[bool, bool]], result: str = "correct") -> Any:  # noqa: ANN401
    chat = JudgeChat(
        {
            "judge_support": {
                "verdicts": [
                    {"sentence": number, "supported": supported, "citation_correct": cited}
                    for number, (supported, cited) in enumerate(support, start=1)
                ]
            },
            "judge_relevance": {"questions": [QUESTION]},
            "judge_correctness": {"result": result},
        }
    )
    scores = asyncio.run(
        AnswerJudge(chat, FakeEmbeddings()).score(
            QUESTION, answer, [chunk("The filter was clogged.")], expected="Clogged filter"
        )
    )
    return scores, chat


def test_scores_follow_the_verdicts() -> None:
    scores, _ = judge(
        "The filter was clogged [1]. The operator slept [1].", [(True, True), (False, False)]
    )

    assert scores.faithfulness == 0.5
    assert scores.citation_correctness == 0.5
    assert scores.answer_relevance == pytest.approx(1)
    assert scores.answer_correctness == 1


def test_a_skipped_sentence_counts_as_unsupported() -> None:
    scores, _ = judge("The filter was clogged [1]. The operator slept [1].", [(True, True)])
    assert scores.faithfulness == 0.5


def test_an_answer_without_sources_fails_without_a_model_call() -> None:
    scores, chat = judge("Probably the filter.", [])
    assert (scores.faithfulness, scores.answer_correctness) == (0, 0)
    assert chat.prompts == []


def test_only_clear_losses_are_regressions() -> None:
    baseline = {"mrr": 0.9, "recall_at_3": 0.9, "faithfulness": 0.9}

    problems = find_regressions({"mrr": 0.88, "recall_at_3": 0.8}, baseline)

    assert problems == ["recall_at_3: 0.800, baseline 0.900"]


def test_dataset_has_expected_answers() -> None:
    dataset = load_dataset()
    assert all(question.expected_answer for question in dataset.questions)


def test_experiment_compares_cited_with_relevant_files() -> None:
    [example] = to_examples(load_dataset(), 1)
    assert example["outputs"]["relevant_files"] == ["Alarm code list.txt"]
    outputs = {"cited_files": ["Alarm code list.txt", "Other.txt"], "failed": False}
    assert cited_relevant_files(outputs, example["outputs"])["score"] == 1
