"""Relevance judgements that survive re-indexing.

Doc IDs change every time the index is rebuilt, so ground truth identifies a relevant
passage by file name plus either its section heading or a distinctive text snippet:

    {"doc": "travel_expense_policy_v2.docx", "section": "Section 4: Expense Claim Submission"}
    {"doc": "dol_fmla_employer_guide.pdf", "contains": "1,250 hours"}
"""
import re
import unicodedata
from typing import Any


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"(?<=\d),(?=\d{3}\b)", "", text)  # 2,500 -> 2500
    return re.sub(r"\s+", " ", text).strip()


def matches_spec(metadata: dict[str, Any], text: str, spec: dict[str, str]) -> bool:
    if metadata.get("filename") != spec["doc"]:
        return False
    if "section" in spec and metadata.get("section") != spec["section"]:
        return False
    if "contains" in spec and normalize(spec["contains"]) not in normalize(text):
        return False
    return True


def matched_specs(metadata: dict[str, Any], text: str, specs: list[dict[str, str]]) -> set[int]:
    """Indexes of the relevance specs this passage satisfies."""
    return {i for i, spec in enumerate(specs) if matches_spec(metadata, text, spec)}
