"""Rank-based retrieval metrics.

`ranked` is a list, one entry per retrieved passage in rank order, holding the set of
relevance-spec indexes that passage satisfies (empty set = not relevant).
"""


def hit_at_k(ranked: list[set[int]], k: int) -> float:
    """1.0 if any of the top-k passages is relevant."""
    return float(any(ranked[:k]))


def recall_at_k(ranked: list[set[int]], n_relevant: int, k: int) -> float:
    """Share of the expected relevant passages found in the top k."""
    if n_relevant == 0:
        return 0.0
    found = set().union(*ranked[:k]) if ranked[:k] else set()
    return len(found) / n_relevant


def precision_at_k(ranked: list[set[int]], k: int) -> float:
    """Share of the top-k passages that are relevant."""
    top = ranked[:k]
    return sum(1 for r in top if r) / k if k else 0.0
