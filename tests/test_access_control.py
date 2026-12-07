"""FR-07: restricted content must not reach employees through any endpoint."""
import pytest

from backend.services.access_service import allowed_access_levels, can_access
from database.models import AccessLevel, DocumentRecord

SOP = "disciplinary_investigation_sop.pdf"


@pytest.mark.parametrize("role, levels", [
    ("employee", ["public"]),
    ("auditor", ["public", "restricted"]),
    ("AUDITOR ", ["public", "restricted"]),
    ("intern", []),
    ("", []),
])
def test_allowed_access_levels(role, levels):
    assert allowed_access_levels(role) == levels


def test_can_access():
    doc = DocumentRecord(doc_id="d", title="t", policy_family="f", access_level=AccessLevel.RESTRICTED,
                         filename="f", file_path="p", file_type="pdf", file_hash="h")
    assert not can_access("employee", doc)
    assert can_access("auditor", doc)


def test_missing_or_invalid_token_is_rejected(api):
    assert api.get("/api/docs", role=None).status_code == 401
    assert api.get("/api/docs", role="not-a-real-token").status_code == 401
    assert api.post("/api/ask", role=None, json={"question": "sick leave days"}).status_code == 401
    # the old role header is no longer trusted
    assert api.client.get("/api/docs", headers={"X-User-Role": "auditor"}).status_code == 401


def test_document_list_is_filtered_by_role(api):
    employee = {d["doc_id"] for d in api.get("/api/docs").json()["documents"]}
    auditor = {d["doc_id"] for d in api.get("/api/docs", role="auditor").json()["documents"]}
    assert api.doc_ids[SOP] not in employee
    assert api.doc_ids[SOP] in auditor
    assert len(auditor) == len(employee) + 1


def test_restricted_document_is_hidden_not_forbidden(api):
    sop = api.doc_ids[SOP]
    assert api.get(f"/api/docs/{sop}").status_code == 404
    assert api.get(f"/api/docs/{sop}", role="auditor").status_code == 200


def test_ask_never_retrieves_restricted_chunks_for_employee(api):
    api.settings.confidence_threshold = 0.0  # force the LLM path
    question = "salary paid during suspension pending inquiry"

    employee = api.post("/api/ask", json={"question": question, "top_k": 20}).json()
    assert all(p["access_level"] == "public" for p in employee["retrieved"])
    assert all(c.metadata["access_level"] == "public" for c in api.llm.seen_chunks)

    auditor = api.post("/api/ask", role="auditor", json={"question": question}).json()
    assert auditor["retrieved"][0]["access_level"] == "restricted"


def test_doc_id_filter_cannot_be_used_to_reach_restricted_docs(api):
    api.settings.confidence_threshold = 0.0
    resp = api.post("/api/ask", json={"question": "investigation timeline", "doc_ids": [api.doc_ids[SOP]]}).json()
    assert resp["status"] == "abstained"
    assert resp["retrieved"] == []


def test_restricted_quotes_are_redacted_in_audit_log(api):
    api.settings.confidence_threshold = 0.0
    ask = api.post("/api/ask", role="auditor", json={"question": "salary paid during suspension pending inquiry"}).json()
    assert ask["citations"][0]["access_level"] == "restricted"
    assert "REDACTED" not in ask["citations"][0]["quote"]  # the auditor sees the quote in the answer...

    log = api.get(f"/api/audit-logs/{ask['audit_id']}", role="auditor").json()
    assert log["contains_restricted"] is True
    assert all("REDACTED" in c["quote"] for c in log["citations_json"])  # ...but the log does not keep it
    assert log["retrieved_chunk_ids"][0] == ask["citations"][0]["chunk_id"]


def test_employees_cannot_upload_delete_or_read_audit_logs(api):
    files = {"file": ("x.txt", b"Section 1: Scope\nPolicy text here.", "text/plain")}
    assert api.post("/api/docs/upload", files=files, data={"access_level": "public"}).status_code == 403
    assert api.delete(f"/api/docs/{api.doc_ids[SOP]}", role="employee").status_code == 403
    assert api.get("/api/audit-logs").status_code == 403
