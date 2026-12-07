import math


def ndcg_at_k(ranked: list[set[int]], n_relevant: int, k: int) -> float:
    """Binary-gain nDCG@k over expected passages.

    A passage earns gain only if it covers an expected passage not already covered higher
    up, so several chunks matching the same expectation do not push the score above 1.
    The ideal ranking places min(n_relevant, k) distinct expected passages first.
    """
    seen: set[int] = set()
    dcg = 0.0
    for rank, rel in enumerate(ranked[:k], start=1):
        new = rel - seen
        if new:
            dcg += 1.0 / math.log2(rank + 1)
            seen |= new
    ideal = sum(1.0 / math.log2(rank + 1) for rank in range(1, min(n_relevant, k) + 1))
    return dcg / ideal if ideal else 0.0
