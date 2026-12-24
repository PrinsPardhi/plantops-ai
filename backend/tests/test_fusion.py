import pytest

from app.retrieval.fusion import reciprocal_rank_fusion


def test_items_found_by_both_rankings_win() -> None:
    fused = reciprocal_rank_fusion([["a", "b"], ["c", "b"]], k=60)

    assert [key for key, _ in fused] == ["b", "a", "c"]
    assert fused[0][1] == pytest.approx(2 / 62)
    assert fused[1][1] == pytest.approx(1 / 61)


def test_a_small_k_favours_the_first_rank() -> None:
    rankings = [["a", "b", "c"], ["d", "e", "c"]]

    assert reciprocal_rank_fusion(rankings, k=1)[0][0] == "a"
    assert reciprocal_rank_fusion(rankings, k=60)[0][0] == "c"


def test_nothing_to_fuse() -> None:
    assert reciprocal_rank_fusion([[], []], k=60) == []
