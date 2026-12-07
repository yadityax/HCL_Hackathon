def reciprocal_rank(ranked: list[set[int]]) -> float:
    """1 / rank of the first relevant passage (0 if none). Averaged over queries this is MRR."""
    for rank, rel in enumerate(ranked, start=1):
        if rel:
            return 1.0 / rank
    return 0.0
