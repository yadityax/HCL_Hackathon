"""FR-05: clause comparison."""
import pytest

from backend.schemas.comparison import CompareResponse, ComparedDocument, LLMClauseDiff, LLMComparison
from backend.schemas.response import LLMCitation
from backend.services.comparison_service import ComparisonService
from tests.conftest import SYN

V2 = "travel_expense_policy_v2.docx"
LEAVE = "leave_policy_v3.1.txt"
SOP = "disciplinary_investigation_sop.pdf"


@pytest.fixture
def v1_id(api):
    """Travel v1 in the same family as v2 (the conftest index has v2 only)."""
    v2 = api.ingestion.doc_repo.get(api.doc_ids[V2])
    return api.ingestion.ingest_path(
        SYN / "travel_expense_policy_v1.pdf", form_metadata={"policy_family": v2.policy_family}
    ).document.doc_id


def compare(api, a, b, topic="expense claim submission deadline", role="employee"):
    return api.post("/api/compare", role=role, json={"doc_a_id": a, "doc_b_id": b, "topic": topic})


def test_compare_two_versions_with_citations_per_side(api, v1_id):
    resp = compare(api, v1_id, api.doc_ids[V2])
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "compared"
    diff = body["differences"][0]
    assert all(c["doc_id"] == v1_id for c in diff["doc_a_citations"])
    assert all(c["doc_id"] == api.doc_ids[V2] for c in diff["doc_b_citations"])
    assert diff["doc_a_citations"][0]["quote_verified"]
    assert "Document B" in body["version_note"] and "current approved version" in body["version_note"]
    assert body["doc_a"]["version"] == "1.0" and body["doc_b"]["version"] == "2.0"
    assert body["retrieved_a"] and body["retrieved_b"]


def test_compare_is_audited(api, v1_id):
    body = compare(api, v1_id, api.doc_ids[V2]).json()
    log = api.get(f"/api/audit-logs/{body['audit_id']}", role="auditor").json()
    assert log["endpoint"] == "compare"
    assert log["doc_ids"] == [v1_id, api.doc_ids[V2]]
    assert {c["side"] for c in log["citations_json"]} == {"A", "B"}
    assert log["prompt_version"].startswith("compare")


def test_unrelated_topic_returns_insufficient_evidence_without_llm(api, v1_id):
    body = compare(api, v1_id, api.doc_ids[V2], topic="stock option vesting schedule").json()
    assert body["status"] == "insufficient_evidence"
    assert body["differences"] == []
    assert not getattr(api.llm, "compare_calls", [])


def test_topic_found_in_one_document_only(api):
    body = compare(api, api.doc_ids[LEAVE], api.doc_ids[V2], topic="sick leave medical certificate").json()
    assert body["doc_a"]["found_relevant_passages"] is True
    assert body["doc_b"]["found_relevant_passages"] is False
    chunks_a, chunks_b, _ = api.llm.compare_calls[-1]
    assert chunks_a and chunks_b == []  # irrelevant passages from B are not sent to the model
    assert body["differences"][0]["change_type"] == "only_in_a"
    assert body["version_note"] is None  # different policies


def test_restricted_document_cannot_be_compared_by_employee(api):
    assert compare(api, api.doc_ids[SOP], api.doc_ids[V2]).status_code == 404
    assert compare(api, api.doc_ids[SOP], api.doc_ids[V2], topic="investigation timeline", role="auditor").status_code == 200


def test_compare_validation(api):
    v2 = api.doc_ids[V2]
    assert compare(api, v2, v2).status_code == 400
    assert compare(api, v2, "missing").status_code == 404
    assert compare(api, v2, api.doc_ids[LEAVE], topic="ab").status_code == 422
    assert api.post("/api/compare", role=None, json={"doc_a_id": v2, "doc_b_id": "x", "topic": "deadline"}).status_code == 401


def _response() -> CompareResponse:
    doc = ComparedDocument(doc_id="x", title="t", version="1", status="approved", effective_date="unknown",
                           found_relevant_passages=True)
    return CompareResponse(topic="t", status="insufficient_evidence", summary="", doc_a=doc, doc_b=doc)


def test_cross_side_and_unverified_citations_are_rejected(api, v1_id):
    service = ComparisonService(api.settings, doc_repo=api.ingestion.doc_repo, generator=api.llm)
    chunks_a = api.ingestion.vector_store.get_chunks({"doc_id": v1_id})[:2]
    chunks_b = api.ingestion.vector_store.get_chunks({"doc_id": api.doc_ids[V2]})[:2]
    result = LLMComparison(status="compared", summary="s", differences=[
        LLMClauseDiff(aspect="wrong side", change_type="changed", doc_a_position="a", doc_b_position="b",
                      doc_a_citations=[LLMCitation(chunk_id=chunks_b[0].chunk_id, quote="x")]),
        LLMClauseDiff(aspect="invented", change_type="changed", doc_a_position="a", doc_b_position="b",
                      doc_a_citations=[LLMCitation(chunk_id=chunks_a[0].chunk_id, quote="this text is not in it")]),
    ])
    response = _response()
    service._apply(response, result, chunks_a, chunks_b)
    assert response.differences == []
    assert response.status == "insufficient_evidence"
    assert any("not from Document A" in w for w in response.grounding_warnings)
    assert any("Dropped the point 'invented'" in w for w in response.grounding_warnings)
