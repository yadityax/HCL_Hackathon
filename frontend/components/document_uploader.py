"""Upload form for auditors: file plus version metadata."""
import datetime as dt

import streamlit as st

from api_client import ApiClient, ApiError

NEW_FAMILY = "— new policy (derive from title) —"
MIME = {"pdf": "application/pdf", "txt": "text/plain",
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


def render_uploader(client: ApiClient, families: list[str]) -> None:
    with st.form("upload_form", clear_on_submit=True):
        file = st.file_uploader("Policy document", type=["pdf", "docx", "txt"])
        c1, c2 = st.columns(2)
        access = c1.radio("Access level", ["public", "restricted"], horizontal=True,
                          help="Restricted documents are visible to auditors only.")
        status = c2.selectbox("Status", ["(detect from document)", "approved", "superseded", "draft", "unknown"])
        title = st.text_input("Title", placeholder="Leave empty to use the document's own title")
        c3, c4 = st.columns(2)
        family = c3.selectbox("Policy family", [NEW_FAMILY, *families],
                              help="Use the same family for every version of one policy.")
        version = c4.text_input("Version", placeholder="e.g. 2.0 (leave empty to detect)")
        c5, c6 = st.columns([0.4, 0.6])
        date_known = c5.checkbox("Set effective date")
        effective = c6.date_input("Effective date", value=dt.date.today())
        submitted = st.form_submit_button("Upload and index", type="primary")

    if not submitted:
        return
    if file is None:
        st.error("Choose a file first.")
        return

    form = {
        "access_level": access,
        "title": title.strip(),
        "policy_family": "" if family == NEW_FAMILY else family,
        "version": version.strip(),
        "status": "" if status.startswith("(") else status,
        "effective_date": effective.isoformat() if date_known else "",
    }
    ext = file.name.rsplit(".", 1)[-1].lower()
    with st.spinner(f"Indexing {file.name}…"):
        try:
            result = client.upload_document(file.name, file.getvalue(), MIME.get(ext, "application/octet-stream"), form)
        except ApiError as exc:
            st.error(f"Upload failed: {exc.detail}")
            return

    doc = result["document"]
    if result["duplicate"]:
        st.info(f"This exact file is already indexed as **{doc['title']}**.")
    else:
        st.success(f"Indexed **{doc['title']}** v{doc['version']} ({doc['status']}, {doc['access_level']}) "
                   f"into {result['chunk_count']} chunks.")
    for w in result.get("warnings", []):
        st.warning(w)
