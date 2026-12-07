"""Render one /api/ask response."""
import pandas as pd
import streamlit as st

from api_client import ApiClient
from components.citation_viewer import render_citations
from components.feedback_form import render_feedback

STATUS = {
    "answered": ("Answered", "green", ":material/check_circle:"),
    "abstained": ("Not in the documents", "orange", ":material/block:"),
    "needs_clarification": ("Needs clarification", "blue", ":material/help:"),
    "conflict": ("Conflicting sources", "red", ":material/warning:"),
    "error": ("Error", "gray", ":material/error:"),
}


def render_status(status: str) -> None:
    label, color, icon = STATUS.get(status, (status, "gray", None))
    st.badge(label, color=color, icon=icon)


def render_answer(resp: dict, client: ApiClient) -> None:
    render_status(resp["status"])
    st.markdown(resp["answer"])

    if resp.get("clarifying_question"):
        st.info(resp["clarifying_question"], icon=":material/help:")
    if resp["status"] == "abstained" and resp.get("missing_evidence"):
        st.caption(f"Why: {resp['missing_evidence']}")

    for w in resp.get("version_warnings", []):
        st.warning(w, icon=":material/history:")
    for w in resp.get("grounding_warnings", []):
        st.caption(f":orange[{w}]")

    render_citations(resp.get("citations", []))

    with st.expander("Retrieval details"):
        meta = [f"model `{resp.get('model', '')}`", f"{resp.get('latency_ms', 0)} ms"]
        if resp.get("best_score") is not None:
            meta.append(f"best similarity {resp['best_score']:.2f}")
        if resp.get("best_rerank_score") is not None:
            meta.append(f"best relevance {resp['best_rerank_score']:.2f}")
        if resp.get("audit_id"):
            meta.append(f"audit id `{resp['audit_id']}`")
        st.caption(" · ".join(meta))
        if resp.get("retrieved"):
            df = pd.DataFrame(resp["retrieved"])[["citation_label", "dense_score", "rerank_score", "access_level"]]
            df.columns = ["Passage", "Similarity", "Relevance", "Access"]
            st.dataframe(df, hide_index=True, width="stretch")

    render_feedback(client, resp.get("audit_id"))
