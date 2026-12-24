"""Measures how good a ranking is, given the documents that are known to be relevant.

All functions take the found IDs in ranked order, without duplicates.
"""

from collections.abc import Collection, Sequence


def recall_at_k(found: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Which share of the relevant documents is among the first k?"""
    return _count_hits(found, relevant, k) / len(relevant)


def precision_at_k(found: Sequence[str], relevant: Collection[str], k: int) -> float:
    """Which share of the first k places is relevant?

    With one relevant document the best possible value at k=5 is 0.2.
    """
    return _count_hits(found, relevant, k) / k


def reciprocal_rank(found: Sequence[str], relevant: Collection[str]) -> float:
    """1 if the first result is relevant, 1/2 if the second is the first relevant one, ...

    The mean over all questions is called MRR.
    """
    for rank, item in enumerate(found, start=1):
        if item in relevant:
            return 1 / rank
    return 0.0


def _count_hits(found: Sequence[str], relevant: Collection[str], k: int) -> int:
    return len(set(found[:k]) & set(relevant))
