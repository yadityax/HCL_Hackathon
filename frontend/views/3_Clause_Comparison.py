import pandas as pd
import streamlit as st

from api_client import ApiError
from components.citation_viewer import render_citation
from components.feedback_form import render_feedback
from components.sidebar import get_client

client = get_client()

CHANGE = {
    "changed": ("Changed", "orange"),
    "only_in_a": ("Only in A", "blue"),
    "only_in_b": ("Only in B", "violet"),
    "same": ("Same", "green"),
}

st.title("Clause comparison")
st.caption("Compare what two documents say about one topic. Only differences stated in the documents are reported.")

try:
    docs = client.list_documents()
except ApiError as exc:
    st.error(exc.detail)
    st.stop()
if len(docs) < 2:
    st.info("At least two documents are needed for a comparison.")
    st.stop()

labels = {f"{d['title']} · v{d['version']} · {d['status']}": d for d in docs}
names = list(labels)

# default to two versions of the same policy, if there are any
default_a, default_b = 0, 1
families: dict[str, list[int]] = {}
for i, d in enumerate(docs):
    families.setdefault(d["policy_family"], []).append(i)
pair = next((idx for idx in families.values() if len(idx) >= 2), None)
if pair:
    default_a, default_b = pair[0], pair[1]

with st.form("compare_form"):
    c1, c2 = st.columns(2)
    a_name = c1.selectbox("Document A", names, index=default_a)
    b_name = c2.selectbox("Document B", names, index=default_b)
    topic = st.text_input("Topic", value="expense claim submission deadline and receipts",
                          help="What to compare, e.g. 'per diem allowance', 'approval thresholds'.")
    submitted = st.form_submit_button("Compare", type="primary")

if submitted:
    doc_a, doc_b = labels[a_name], labels[b_name]
    if doc_a["doc_id"] == doc_b["doc_id"]:
        st.error("Choose two different documents.")
        st.stop()
    with st.spinner("Comparing…"):
        try:
            st.session_state.compare_result = client.compare(doc_a["doc_id"], doc_b["doc_id"], topic)
        except ApiError as exc:
            st.session_state.compare_result = None
            st.error(exc.detail)

result = st.session_state.get("compare_result")
if not result:
    st.stop()

st.divider()
a, b = result["doc_a"], result["doc_b"]
h1, h2 = st.columns(2)
for col, doc, name in ((h1, a, "A"), (h2, b, "B")):
    with col.container(border=True):
        st.markdown(f"**Document {name}:** {doc['title']}")
        st.caption(f"v{doc['version']} · {doc['status']} · effective {doc['effective_date']}")
        if not doc["found_relevant_passages"]:
            st.caption(":orange[No passage in this document addresses the topic.]")

if result.get("version_note"):
    st.info(result["version_note"], icon=":material/history:")

if result["status"] != "compared":
    st.warning(result["summary"])
else:
    st.markdown(f"**Summary:** {result['summary']}")
    for diff in result["differences"]:
        label, color = CHANGE.get(diff["change_type"], (diff["change_type"], "gray"))
        with st.container(border=True):
            t1, t2 = st.columns([0.8, 0.2])
            t1.markdown(f"#### {diff['aspect']}")
            with t2:
                st.badge(label, color=color)
            ca, cb = st.columns(2)
            with ca:
                st.markdown(f"**A:** {diff['doc_a_position']}")
                for i, c in enumerate(diff["doc_a_citations"], start=1):
                    render_citation(c, i)
            with cb:
                st.markdown(f"**B:** {diff['doc_b_position']}")
                for i, c in enumerate(diff["doc_b_citations"], start=1):
                    render_citation(c, i)

for w in result.get("grounding_warnings", []):
    st.caption(f":orange[{w}]")

with st.expander("Retrieval details"):
    st.caption(f"model `{result.get('model', '')}` · {result.get('latency_ms', 0)} ms · audit id `{result.get('audit_id')}`")
    for name, key in (("A", "retrieved_a"), ("B", "retrieved_b")):
        if result.get(key):
            df = pd.DataFrame(result[key])[["citation_label", "dense_score", "rerank_score"]]
            df.columns = [f"Document {name} passage", "Similarity", "Relevance"]
            st.dataframe(df, hide_index=True, width="stretch")

render_feedback(client, result.get("audit_id"))
