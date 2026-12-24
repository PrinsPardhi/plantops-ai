"""Reciprocal Rank Fusion (RRF): merges several rankings into one.

Dense and sparse scores use different scales, so adding them makes no sense. RRF only looks
at positions: an item gets 1 / (k + rank) from every ranking that contains it.

Example with k=60: an item at rank 1 and rank 3 gets 1/61 + 1/63 = 0.0323. That beats an
item that is at rank 1 in only one ranking (1/61 = 0.0164).
"""

from collections import defaultdict
from collections.abc import Hashable, Iterable


def reciprocal_rank_fusion[Key: Hashable](
    rankings: Iterable[Iterable[Key]], *, k: int
) -> list[tuple[Key, float]]:
    """Return every item once with its fused score, best first.

    Works with anything that can be compared, such as chunk IDs. Each ranking must not
    contain an item twice.
    """
    scores: defaultdict[Key, float] = defaultdict(float)
    for ranking in rankings:
        for rank, key in enumerate(ranking, start=1):
            scores[key] += 1 / (k + rank)
    # sorted keeps the order of equal scores, so the result is always the same.
    return sorted(scores.items(), key=lambda item: item[1], reverse=True)
