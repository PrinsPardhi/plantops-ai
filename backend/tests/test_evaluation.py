import pytest

from app.evaluation.benchmark import load_dataset
from app.evaluation.metrics import precision_at_k, recall_at_k, reciprocal_rank

FOUND = ["x", "a", "y", "b", "z"]


def test_recall_is_the_share_of_relevant_documents_found() -> None:
    assert recall_at_k(FOUND, ["a", "b"], 1) == 0
    assert recall_at_k(FOUND, ["a", "b"], 3) == 0.5
    assert recall_at_k(FOUND, ["a", "b"], 5) == 1


def test_precision_is_the_share_of_relevant_places() -> None:
    assert precision_at_k(FOUND, ["a", "b"], 2) == 0.5
    assert precision_at_k(FOUND, ["a", "b"], 5) == pytest.approx(0.4)
    # Finding fewer than k documents does not improve the value.
    assert precision_at_k(["a"], ["a"], 5) == pytest.approx(0.2)


def test_reciprocal_rank_uses_the_first_hit() -> None:
    assert reciprocal_rank(FOUND, ["b", "a"]) == 0.5
    assert reciprocal_rank(FOUND, ["missing"]) == 0


def test_dataset_is_consistent() -> None:
    dataset = load_dataset()
    ids = [document.id for document in dataset.documents]

    assert len(set(ids)) == len(ids)
    for question in dataset.questions:
        assert question.relevant
        assert set(question.relevant) <= set(ids), question.question
        assert (len(question.relevant) > 1) == (question.type == "multiple"), question.question
