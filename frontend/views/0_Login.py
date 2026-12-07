"""Log in / sign up. New users choose a unique username; auditors also need the access code."""
import re

import streamlit as st

from api_client import ApiClient, ApiError
from components.sidebar import sign_in

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
client = ApiClient()

_, center, _ = st.columns([0.2, 0.6, 0.2])
with center:
    st.title(":material/policy: Policy Compliance Assistant")
    st.caption("Answers from your company's policy documents, with the exact source behind every statement.")

    login_tab, signup_tab = st.tabs(["Log in", "Create account"])

    # ---------- log in ----------
    with login_tab:
        with st.form("login_form"):
            username = st.text_input("Username", autocomplete="username")
            password = st.text_input("Password", type="password", autocomplete="current-password")
            submitted = st.form_submit_button("Log in", type="primary", width="stretch")
        if submitted:
            if not username or not password:
                st.error("Enter your username and password.")
            else:
                try:
                    result = client.login(username.strip(), password)
                    sign_in(result["token"], result["user"])
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.detail)

    # ---------- sign up (plain widgets, so every field is checked as you type) ----------
    with signup_tab:
        full_name = st.text_input("Full name", key="su_name")

        new_username = st.text_input("Username", key="su_username",
                                     help="3-30 characters: letters, numbers, dot, dash or underscore. Must be unique.")
        username_ok = False
        if new_username:
            if not USERNAME_RE.match(new_username.strip()):
                st.warning("Use 3-30 characters: letters, numbers, dot, dash or underscore.", icon=":material/warning:")
            else:
                try:
                    if client.username_available(new_username.strip())["available"]:
                        st.caption(":green[:material/check: Username is available]")
                        username_ok = True
                    else:
                        st.warning(f"Username **{new_username.strip()}** is already taken. Please choose another.",
                                   icon=":material/person_off:")
                except ApiError as exc:
                    st.error(exc.detail)

        new_password = st.text_input("Password", type="password", key="su_password", autocomplete="new-password")
        rules = {
            "At least 8 characters": len(new_password) >= 8,
            "At least one letter": bool(re.search(r"[A-Za-z]", new_password)),
            "At least one number": bool(re.search(r"\d", new_password)),
        }
        if new_password:
            st.caption("  ·  ".join(f":{'green' if ok else 'orange'}[{'✓' if ok else '✗'} {rule}]"
                                    for rule, ok in rules.items()))
        confirm = st.text_input("Confirm password", type="password", key="su_confirm", autocomplete="new-password")
        if confirm and confirm != new_password:
            st.warning("Passwords do not match.", icon=":material/warning:")

        role = st.radio("I am", ["employee", "auditor"], format_func=str.title, horizontal=True, key="su_role")
        auditor_code = ""
        if role == "auditor":
            auditor_code = st.text_input("Auditor access code", type="password", key="su_code",
                                         help="Auditors can see restricted documents. Ask your administrator for the code.")

        ready = (bool(full_name.strip()) and username_ok and all(rules.values())
                 and confirm == new_password and (role == "employee" or bool(auditor_code)))
        if st.button("Create account", type="primary", width="stretch", disabled=not ready):
            try:
                client.signup(full_name.strip(), new_username.strip(), new_password, role, auditor_code)
                result = client.login(new_username.strip(), new_password)
                sign_in(result["token"], result["user"])
                st.rerun()
            except ApiError as exc:
                st.error(exc.detail)
