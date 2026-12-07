"""Policy Compliance Assistant - Streamlit entry point.

Run from the project root (with the backend already running):
    streamlit run frontend/app.py

Visitors see only the login / sign-up page. After login the pages shown depend on the
role stored with the account; the backend enforces the same rules on every request.
"""
import streamlit as st

from api_client import ApiError, SessionExpired
from components.sidebar import current_user, get_client, render_greeting, render_sidebar, sign_out

st.set_page_config(page_title="Policy Compliance Assistant", page_icon=":material/policy:", layout="wide")

if current_user() is not None:
    # confirm the session is still valid; expired or revoked tokens go back to the login page
    try:
        st.session_state.user = get_client().me()
    except SessionExpired:
        sign_out(call_backend=False)
        st.toast("Your session expired. Please log in again.", icon=":material/lock_clock:")
    except ApiError:
        pass  # backend unreachable: the sidebar shows the error

user = current_user()
if user is None:
    st.navigation([st.Page("views/0_Login.py", title="Log in", icon=":material/login:")], position="hidden").run()
    st.stop()

ask = st.Page("views/2_Policy_QA.py", title="Ask a question", icon=":material/forum:", default=True)
compare = st.Page("views/3_Clause_Comparison.py", title="Compare policies", icon=":material/compare:")

if user["role"] == "auditor":
    pages = {
        "Assistant": [ask, compare],
        "Auditor controls": [
            st.Page("views/1_Document_Management.py", title="Manage documents", icon=":material/folder_managed:"),
            st.Page("views/4_Audit_History.py", title="Audit history", icon=":material/fact_check:"),
            st.Page("views/5_Evaluation_Dashboard.py", title="Evaluation", icon=":material/monitoring:"),
        ],
    }
else:
    pages = {
        "Assistant": [ask, compare],
        "My access": [st.Page("views/1_Document_Management.py", title="Policy library", icon=":material/folder_open:")],
    }

page = st.navigation(pages)
render_sidebar()
render_greeting()
try:
    page.run()
except SessionExpired:
    sign_out(call_backend=False)
    st.toast("Your session expired. Please log in again.", icon=":material/lock_clock:")
    st.rerun()
