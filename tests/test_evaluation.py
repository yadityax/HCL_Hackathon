"""Unit tests for the evaluation metrics (no index or LLM needed)."""
import json
from pathlib import Path

import pytest

from evaluation.abstention.abstention_evaluator import abstention_metrics, leaked
from evaluation.generation.citation_quality import citation_scores
from evaluation.generation.correctness import fact_coverage
from evaluation.generation.faithfulness import answer_numbers, numeric_grounding
from evaluation.matching import matched_specs, matches_spec
from evaluation.retrieval.mrr import reciprocal_rank
from evaluation.retrieval.ndcg import ndcg_at_k
from evaluation.retrieval.recall_precision import hit_at_k, precision_at_k, recall_at_k

DATASETS = Path(__file__).resolve().parents[1] / "evaluation" / "datasets"
META = {"filename": "travel_v2.docx", "section": "Section 4: Claims"}


def test_spec_matching_by_section_and_text():
    assert matches_spec(META, "within 15 days", {"doc": "travel_v2.docx", "section": "Section 4: Claims"})
    assert not matches_spec(META, "x", {"doc": "other.pdf", "section": "Section 4: Claims"})
    assert matches_spec(META, "at least 1,250 hours", {"doc": "travel_v2.docx", "contains": "1250 HOURS"})
    assert matched_specs(META, "t", [{"doc": "x"}, {"doc": "travel_v2.docx"}]) == {1}


def test_rank_metrics():
    ranked = [set(), {0}, set(), {1}, {0}]
    assert hit_at_k(ranked, 1) == 0 and hit_at_k(ranked, 2) == 1
    assert recall_at_k(ranked, 2, 3) == 0.5 and recall_at_k(ranked, 2, 5) == 1.0
    assert precision_at_k(ranked, 5) == pytest.approx(0.6)
    assert reciprocal_rank(ranked) == 0.5
    assert reciprocal_rank([set(), set()]) == 0


def test_ndcg_is_one_for_ideal_and_never_above_one():
    assert ndcg_at_k([{0}, {1}, set()], 2, 5) == pytest.approx(1.0)
    assert ndcg_at_k([{0}, {0}, {0}], 1, 5) == pytest.approx(1.0)  # duplicates earn no extra gain
    assert 0 < ndcg_at_k([set(), {0}], 1, 5) < 1


def test_fact_coverage_normalises_numbers_and_case():
    assert fact_coverage("Claims are due within 15 Days.", ["15 days"]) == 1.0
    assert fact_coverage("INR 2500 per day", ["2,500"]) == 1.0
    assert fact_coverage("INR 2,000", ["2,000", "2,500"]) == 0.5
    assert fact_coverage("anything", []) == 1.0


def test_numeric_grounding_ignores_labels_and_titles():
    assert answer_numbers("Section 4 of version 2.0 (2025-01-01) says 15 days") == {"15"}
    assert numeric_grounding("Within 15 days.", ["Claims within 15 days of trip"]) == 1.0
    assert numeric_grounding("Within 10 days.", ["Claims within 15 days"]) == 0.0
    assert numeric_grounding("No numbers here.", ["x"]) is None
    assert numeric_grounding("IRS Publication 463 says 70 cents", ["70 cents per mile"],
                             ["IRS Publication 463, Standard Mileage Rate"]) == 1.0


def test_citation_scores():
    meta = {"c1": {**META, "text": "a"}, "c2": {"filename": "other.pdf", "section": "", "text": "b"}}
    cits = [{"chunk_id": "c1", "quote_verified": True}, {"chunk_id": "c2", "quote_verified": False}]
    scores = citation_scores(cits, meta, [{"doc": "travel_v2.docx", "section": "Section 4: Claims"}])
    assert scores == {"citation_precision": 0.5, "citation_hit": 1.0, "quote_verified": 0.5}
    assert citation_scores([], meta, [])["citation_hit"] == 0.0


def test_abstention_metrics_and_leakage():
    m = abstention_metrics(should_decline=[True, True, False, False], declined=[True, False, True, False])
    assert m == {"abstention_recall": 0.5, "abstention_precision": 0.5, "false_abstention_rate": 0.5}

    safe = {"answer": "Not in your documents.", "citations": [], "retrieved": [{"chunk_id": "x", "access_level": "public"}]}
    assert leaked(safe, ["21 working days"]) == []
    leaky = {"answer": "It takes 21 working days.", "citations": [],
             "retrieved": [{"chunk_id": "y", "access_level": "restricted"}]}
    assert len(leaked(leaky, ["21 working days"])) == 2


def test_datasets_are_well_formed():
    gt = json.loads((DATASETS / "ground_truth.json").read_text())
    ab = json.loads((DATASETS / "abstention_test.json").read_text())
    rt = json.loads((DATASETS / "retrieval_test.json").read_text())
    ids = [i["id"] for i in gt + ab + rt]
    assert len(ids) == len(set(ids))
    for item in gt:
        assert item["task"] in ("ask", "compare") and item["expected_status"]
        if item["task"] == "ask":
            assert item["relevant"] and item["role"] in ("employee", "auditor")
    assert all(i["reason"] in ("not_stated", "out_of_scope", "restricted") for i in ab)
    assert all(i.get("forbidden_text") for i in ab if i["reason"] == "restricted")
