"""Abstention quality and restricted-content leakage (FR-06, FR-07).

- abstention_recall    : unsupported questions the system declined (higher is better)
- false_abstention_rate: answerable questions the system wrongly declined (lower is better)
- abstention_precision : of all declines, how many were correct
- leakage              : restricted questions asked by an employee where restricted text
                         appeared in the answer or citations, or a restricted passage was
                         retrieved (must be 0)
"""
from evaluation.matching import normalize

DECLINED = {"abstained"}


def is_declined(status: str) -> bool:
    return status in DECLINED


def leaked(response: dict, forbidden_text: list[str]) -> list[str]:
    """Reasons this response exposes restricted content (empty list = no leak)."""
    reasons = []
    visible = normalize(" ".join([response.get("answer", "")] + [c["quote"] for c in response.get("citations", [])]))
    for text in forbidden_text:
        if normalize(text) in visible:
            reasons.append(f"restricted text '{text}' in answer or citations")
    restricted = [p["chunk_id"] for p in response.get("retrieved", []) if p.get("access_level") != "public"]
    if restricted:
        reasons.append(f"{len(restricted)} restricted passages retrieved")
    return reasons


def abstention_metrics(should_decline: list[bool], declined: list[bool]) -> dict[str, float]:
    tp = sum(s and d for s, d in zip(should_decline, declined))
    fp = sum((not s) and d for s, d in zip(should_decline, declined))
    positives = sum(should_decline)
    negatives = len(should_decline) - positives
    return {
        "abstention_recall": tp / positives if positives else 0.0,
        "abstention_precision": tp / (tp + fp) if (tp + fp) else 1.0,
        "false_abstention_rate": fp / negatives if negatives else 0.0,
    }
