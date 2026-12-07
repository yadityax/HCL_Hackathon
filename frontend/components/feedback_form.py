"""Thumbs up/down plus optional comment, linked to the audit record of an answer."""
import streamlit as st

from api_client import ApiClient, ApiError


def render_feedback(client: ApiClient, audit_id: str | None) -> None:
    if not audit_id:
        return
    sent = st.session_state.setdefault("feedback_sent", set())
    if audit_id in sent:
        st.caption("Thanks, your feedback was recorded.")
        return

    cols = st.columns([0.2, 0.8])
    with cols[0]:
        rating = st.feedback("thumbs", key=f"fb_rating_{audit_id}")
    if rating is None:
        cols[1].caption("Was this helpful?")
        return
    with cols[1]:
        comment = st.text_input("Comment (optional)", key=f"fb_comment_{audit_id}",
                                placeholder="What was right or wrong?", label_visibility="collapsed")
        if st.button("Send feedback", key=f"fb_send_{audit_id}"):
            try:
                client.feedback(audit_id, "helpful" if rating == 1 else "not_helpful", comment)
                sent.add(audit_id)
                st.rerun()
            except ApiError as exc:
                st.error(f"Could not save feedback: {exc.detail}")
