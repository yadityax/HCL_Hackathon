import json

import pandas as pd
import streamlit as st

from api_client import ApiError
from components.sidebar import get_client, require_auditor

client = get_client()

st.title("Audit history")
st.caption("Every answer and comparison, with the passages it was based on and the settings that produced it.")
if not require_auditor(client.role):
    st.stop()

f1, f2 = st.columns([0.3, 0.7])
endpoint = f1.selectbox("Type", ["all", "ask", "compare"])
limit = f2.slider("Show last", 10, 200, 50, step=10)

try:
    logs = client.audit_logs(limit=limit, endpoint=None if endpoint == "all" else endpoint)
except ApiError as exc:
    st.error(exc.detail)
    st.stop()

if not logs:
    st.info("No audit records yet. Ask a question on the Policy Q&A page.")
    st.stop()

table = pd.DataFrame([{
    "Time (UTC)": log["created_at"].replace("T", " ")[:19],
    "Type": log["endpoint"],
    "User": log.get("username") or "-",
    "Role": log["user_role"],
    "Question": log["question"],
    "Status": log["answer_status"],
    "Citations": len(log["citations_json"]),
    "Restricted": log["contains_restricted"],
    "Feedback": ", ".join(f["rating"] for f in log["feedback"]) or "—",
    "Latency (ms)": log["latency_ms"],
    "Audit ID": log["audit_id"],
} for log in logs])

event = st.dataframe(table, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row")
st.download_button("Download as CSV", table.to_csv(index=False), "audit_log.csv", "text/csv",
                   icon=":material/download:")

selected = event.selection.rows
if not selected:
    st.caption("Select a row to see its full record.")
    st.stop()

log = logs[selected[0]]
st.divider()
st.subheader("Record details")
d1, d2, d3, d4 = st.columns(4)
d1.metric("Status", log["answer_status"])
d2.metric("Latency", f"{log['latency_ms']} ms")
d3.metric("Passages", len(log["retrieved_chunk_ids"]))
d4.metric("Restricted content", "yes" if log["contains_restricted"] else "no")

st.markdown(f"**Question:** {log['question']}")
st.markdown(f"**Answer:** {log['answer']}")
for w in log["version_warnings"]:
    st.warning(w, icon=":material/history:")

if log["citations_json"]:
    st.markdown("**Citations** (quotes from restricted documents are redacted in the log)")
    st.dataframe(pd.DataFrame(log["citations_json"])[
        [c for c in ("side", "citation_label", "quote", "quote_verified", "chunk_id") if c in log["citations_json"][0]]
    ], hide_index=True, width="stretch")

st.markdown("**Reproducibility**")
st.dataframe(pd.DataFrame({
    "chunk_id": log["retrieved_chunk_ids"],
    "score": log["retrieval_scores"],
}), hide_index=True, width="stretch")
st.code(json.dumps({
    "llm_model": log["llm_model"],
    "embedding_model": log["embedding_model"],
    "prompt_version": log["prompt_version"],
    "top_k": log["top_k"],
    "confidence_threshold": log["confidence_threshold"],
}, indent=2), language="json")

if log["feedback"]:
    st.markdown("**Feedback**")
    st.dataframe(pd.DataFrame(log["feedback"])[["created_at", "user_role", "rating", "comment"]],
                 hide_index=True, width="stretch")
