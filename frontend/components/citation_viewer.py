"""Readable citations: document, version, status, section/page and the verbatim quote."""
import streamlit as st

STATUS_COLOR = {"approved": "green", "superseded": "orange", "draft": "violet", "unknown": "gray"}


def _location(c: dict) -> str:
    parts = []
    if c.get("section"):
        parts.append(c["section"])
    if c.get("page_start"):
        start, end = c["page_start"], c.get("page_end") or c["page_start"]
        parts.append(f"p. {start}" if start == end else f"pp. {start}-{end}")
    return " · ".join(parts) or "no section recorded"


def render_citation(c: dict, index: int) -> None:
    version = f"v{c['version']}" if c.get("version") and c["version"] != "unknown" else "version unknown"
    with st.container(border=True):
        top = st.columns([0.75, 0.25])
        top[0].markdown(f"**[{index}] {c['doc_title']}** · {version}")
        with top[1]:
            st.badge(c.get("status", "unknown"), color=STATUS_COLOR.get(c.get("status"), "gray"))
        st.caption(_location(c) + (" · restricted" if c.get("access_level") == "restricted" else ""))
        st.markdown(f"> {c['quote']}")
        if not c.get("quote_verified", True):
            st.caption(":orange[Quote could not be found verbatim in the passage; treat with caution.]")


def render_citations(citations: list[dict], title: str = "Sources") -> None:
    if not citations:
        return
    st.markdown(f"**{title}**")
    for i, c in enumerate(citations, start=1):
        render_citation(c, i)
