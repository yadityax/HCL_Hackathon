"""Answer correctness against reference facts.

Each ground-truth item lists the key facts a correct answer must contain (e.g. "15 days",
"2,500"). Matching is case-, whitespace- and thousands-separator-insensitive.
"""
from evaluation.matching import normalize


def fact_coverage(answer: str, must_include: list[str]) -> float:
    """Share of required facts present in the answer (1.0 when nothing is required)."""
    if not must_include:
        return 1.0
    text = normalize(answer)
    return sum(1 for fact in must_include if normalize(fact) in text) / len(must_include)


def status_correct(status: str, expected: list[str]) -> bool:
    return status in expected
