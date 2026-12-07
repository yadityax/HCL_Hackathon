from tests.conftest import SYN


def test_health(api):
    body = api.get("/api/health", role=None).json()
    assert body["status"] == "ok"
    assert body["indexed_chunks"] == api.ingestion.vector_store.count() > 0


def test_upload_document_with_form_metadata(api):
    with open(SYN / "travel_expense_policy_v1.pdf", "rb") as f:
        resp = api.post(
            "/api/docs/upload", role="auditor",
            files={"file": ("travel_expense_policy_v1.pdf", f, "application/pdf")},
            data={"access_level": "public", "policy_family": "travel_expense", "status": "superseded"},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["duplicate"] is False and body["chunk_count"] > 0
    doc = body["document"]
    assert (doc["version"], doc["status"], doc["policy_family"]) == ("1.0", "superseded", "travel_expense")
    assert "file_path" not in doc and "file_hash" not in doc


def test_upload_duplicate_and_validation_errors(api):
    content = (SYN / "leave_policy_v3.1.txt").read_bytes()
    dup = api.post("/api/docs/upload", role="auditor",
                   files={"file": ("leave.txt", content, "text/plain")}, data={"access_level": "public"})
    assert dup.status_code == 201 and dup.json()["duplicate"] is True

    bad_type = api.post("/api/docs/upload", role="auditor",
                        files={"file": ("x.csv", b"a,b", "text/csv")}, data={"access_level": "public"})
    assert bad_type.status_code == 415

    empty = api.post("/api/docs/upload", role="auditor",
                     files={"file": ("e.txt", b"   \n", "text/plain")}, data={"access_level": "public"})
    assert empty.status_code == 422

    no_access_level = api.post("/api/docs/upload", role="auditor",
                               files={"file": ("y.txt", b"Section 1: A\nText.", "text/plain")})
    assert no_access_level.status_code == 422


def test_list_filters_and_delete(api):
    travel = api.doc_ids["travel_expense_policy_v2.docx"]
    approved = api.get("/api/docs", params={"status": "approved"}).json()
    assert travel in {d["doc_id"] for d in approved["documents"]}

    assert api.delete(f"/api/docs/{travel}").status_code == 204
    assert api.get(f"/api/docs/{travel}").status_code == 404
    assert api.delete(f"/api/docs/{travel}").status_code == 404


def test_ask_returns_cited_answer_and_writes_audit(api):
    resp = api.post("/api/ask", json={"question": "How many days of sick leave do I get?"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "answered"
    assert body["citations"][0]["doc_title"] and body["citations"][0]["section"]
    assert body["audit_id"]

    log = api.get(f"/api/audit-logs/{body['audit_id']}", role="auditor").json()
    assert log["question"] == "How many days of sick leave do I get?"
    assert log["user_role"] == "employee"
    assert log["retrieved_chunk_ids"] == [p["chunk_id"] for p in body["retrieved"]]
    assert log["prompt_version"] and log["embedding_model"] and log["top_k"] == 5


def test_abstention_is_also_audited(api):
    body = api.post("/api/ask", json={"question": "What is the stock option vesting schedule?"}).json()
    assert body["status"] == "abstained"
    log = api.get(f"/api/audit-logs/{body['audit_id']}", role="auditor").json()
    assert log["answer_status"] == "abstained"


def test_ask_validation(api):
    assert api.post("/api/ask", json={"question": "hi"}).status_code == 422
    assert api.post("/api/ask", json={"question": "sick leave", "top_k": 99}).status_code == 422


def test_feedback_flow(api):
    emp = api.post("/api/ask", json={"question": "How many days of sick leave do I get?"}).json()
    aud = api.post("/api/ask", role="auditor", json={"question": "How many days of sick leave do I get?"}).json()

    ok = api.post("/api/feedback", json={"audit_id": emp["audit_id"], "rating": "helpful", "comment": "correct"})
    assert ok.status_code == 201
    # employees cannot rate answers given to auditors; auditors can rate any answer
    assert api.post("/api/feedback", json={"audit_id": aud["audit_id"], "rating": "helpful"}).status_code == 404
    assert api.post("/api/feedback", role="auditor",
                    json={"audit_id": emp["audit_id"], "rating": "not_helpful"}).status_code == 201
    assert api.post("/api/feedback", json={"audit_id": "missing", "rating": "helpful"}).status_code == 404
    assert api.post("/api/feedback", json={"audit_id": emp["audit_id"], "rating": "great"}).status_code == 422

    log = api.get(f"/api/audit-logs/{emp['audit_id']}", role="auditor").json()
    assert sorted(f["rating"] for f in log["feedback"]) == ["helpful", "not_helpful"]


def test_audit_log_listing(api):
    for q in ("sick leave days", "travel claim deadline", "annual leave carry forward"):
        api.post("/api/ask", json={"question": q})
    page = api.get("/api/audit-logs", role="auditor", params={"limit": 2}).json()
    assert page["count"] == 2 and page["limit"] == 2
    assert api.get("/api/audit-logs", role="auditor", params={"endpoint": "compare"}).json()["count"] == 0
    assert api.get("/api/audit-logs/nope", role="auditor").status_code == 404
