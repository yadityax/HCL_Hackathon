"""Reciprocal Rank Fusion: merge ranked lists without comparing their (incompatible) scores.

score(d) = sum over lists of 1 / (k + rank_in_list(d)),   rank starting at 1.
"""


def reciprocal_rank_fusion(ranked_lists: list[list[str]], k: int = 60) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for rank, item_id in enumerate(ranked, start=1):
            scores[item_id] = scores.get(item_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
