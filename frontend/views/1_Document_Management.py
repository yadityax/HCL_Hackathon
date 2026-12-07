import pandas as pd
import streamlit as st

from api_client import ApiError
from components.document_uploader import render_uploader
from components.sidebar import get_client

client = get_client()
role = client.role

st.title("Manage documents" if role == "auditor" else "Policy library")

try:
    docs = client.list_documents()
except ApiError as exc:
    st.error(exc.detail)
    st.stop()

if role == "auditor":
    with st.expander("Upload a policy document", icon=":material/upload:"):
        render_uploader(client, sorted({d["policy_family"] for d in docs}))
        # refresh the list so a new upload appears immediately
        docs = client.list_documents()
else:
    st.caption("These are the policy documents you can access. Answers and comparisons use only these.")

if not docs:
    st.info("No documents are indexed yet.")
    st.stop()

f1, f2, f3 = st.columns(3)
status_filter = f1.multiselect("Status", sorted({d["status"] for d in docs}))
family_filter = f2.multiselect("Policy family", sorted({d["policy_family"] for d in docs}))
search = f3.text_input("Search title", placeholder="e.g. travel")

rows = [
    d for d in docs
    if (not status_filter or d["status"] in status_filter)
    and (not family_filter or d["policy_family"] in family_filter)
    and (not search or search.lower() in d["title"].lower())
]

m1, m2, m3, m4 = st.columns(4)
m1.metric("Documents", len(rows))
m2.metric("Approved", sum(d["status"] == "approved" for d in rows))
m3.metric("Superseded / unknown", sum(d["status"] in ("superseded", "unknown", "draft") for d in rows))
m4.metric("Chunks", sum(d["chunk_count"] for d in rows))

table = pd.DataFrame(rows)[[
    "title", "version", "status", "effective_date", "access_level", "policy_family",
    "file_type", "page_count", "chunk_count", "source", "doc_id",
]]
st.dataframe(
    table,
    hide_index=True,
    width="stretch",
    column_config={
        "title": "Title", "version": "Version", "status": "Status", "effective_date": "Effective",
        "access_level": "Access", "policy_family": "Family", "file_type": "Type",
        "page_count": st.column_config.NumberColumn("Pages"),
        "chunk_count": st.column_config.NumberColumn("Chunks"),
        "source": "Source", "doc_id": "Document ID",
    },
)

unknown = [d for d in rows if "unknown" in (d["version"], d["effective_date"], d["status"])]
if unknown:
    st.warning(
        "Some documents have an unknown version, effective date or status: "
        + ", ".join(f"**{d['title']}**" for d in unknown)
        + ". Answers based on them are flagged.",
        icon=":material/history:",
    )

if role == "auditor":
    with st.expander("Delete a document", icon=":material/delete:"):
        labels = {f"{d['title']} v{d['version']} ({d['status']})": d["doc_id"] for d in rows}
        choice = st.selectbox("Document", list(labels))
        confirm = st.checkbox("I understand this removes the document and its index entries.")
        if st.button("Delete", type="primary", disabled=not confirm):
            try:
                client.delete_document(labels[choice])
                st.success(f"Deleted {choice}.")
                st.rerun()
            except ApiError as exc:
                st.error(exc.detail)
