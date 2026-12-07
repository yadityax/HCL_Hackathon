"""Logged-in session helpers and the sidebar shown on every page after login."""
from html import escape

import streamlit as st

from api_client import ApiClient, ApiError

# One colour per role, used for the greeting highlight and the sidebar badge.
ROLE_COLOR = {"employee": "#2a78d6", "auditor": "#6f55c9"}
ROLE_BADGE = {"employee": "blue", "auditor": "violet"}

ROLE_HELP = {
    "employee": "You can ask questions and compare policies using public documents.",
    "auditor": "You can see restricted documents, manage the library, and review the audit trail and evaluation.",
}


def current_user() -> dict | None:
    return st.session_state.get("user")


def get_client() -> ApiClient:
    user = current_user() or {}
    return ApiClient(token=st.session_state.get("token"), role=user.get("role", ""))


def sign_in(token: str, user: dict) -> None:
    st.session_state.token = token
    st.session_state.user = user


def sign_out(call_backend: bool = True) -> None:
    if call_backend and st.session_state.get("token"):
        try:
            get_client().logout()
        except ApiError:
            pass  # already expired - nothing to revoke
    st.session_state.clear()


def render_sidebar() -> None:
    user = current_user()
    with st.sidebar:
        with st.container(border=True):
            st.markdown(f"**{user['full_name']}**")
            st.caption(f"@{user['username']}")
            st.badge(user["role"].title(), color=ROLE_BADGE.get(user["role"], "gray"), icon=":material/badge:")
            st.caption(ROLE_HELP[user["role"]])
            if st.button("Log out", icon=":material/logout:", width="stretch", key="logout_button"):
                sign_out()
                st.rerun()
        try:
            health = get_client().health()
            st.caption(f":material/check_circle: Backend online · {health['indexed_chunks']} chunks · "
                       f"{health['llm_model']}")
        except ApiError as exc:
            st.error(exc.detail, icon=":material/error:")


def render_greeting() -> None:
    user = current_user()
    role = user["role"]
    article = "an" if role[0] in "aeiou" else "a"
    color = ROLE_COLOR.get(role, "#6e7781")
    # the name is user input, so it is escaped before going into HTML
    st.markdown(
        f'<div style="font-size:1.45rem; font-weight:600; margin:0.2rem 0 0.6rem;">'
        f'👋 Hello {escape(user["full_name"])}, you are {article} '
        f'<span style="background:{color}; color:#ffffff; font-weight:700; padding:0.12em 0.6em; '
        f'border-radius:0.45em; letter-spacing:0.02em;">{escape(role.title())}</span></div>',
        unsafe_allow_html=True,
    )


def require_auditor(role: str) -> bool:
    if role != "auditor":
        st.info("This page is available to auditors only.", icon=":material/lock:")
        return False
    return True
