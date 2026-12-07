"""Accounts, login sessions and identity-based access."""
import sqlite3

import pytest

from backend.core.config import Settings
from backend.services.auth_service import (
    AuthService,
    InvalidCredentialsError,
    InvalidSignupError,
    UsernameTakenError,
    hash_password,
    password_problems,
    verify_password,
)
from database.db_manager import init_db
from tests.conftest import AUDITOR_CODE


@pytest.fixture
def auth(tmp_path) -> AuthService:
    settings = Settings(sqlite_path=tmp_path / "app.db", auditor_signup_code="secret-code", session_ttl_hours=1)
    init_db(settings.sqlite_path)
    return AuthService(settings)


# ---------- passwords ----------

def test_password_hashing_is_salted_and_verifiable():
    h1, h2 = hash_password("Secret123"), hash_password("Secret123")
    assert h1 != h2 and h1.startswith("scrypt$")
    assert verify_password("Secret123", h1) and not verify_password("secret123", h1)
    assert not verify_password("x", "garbage")


@pytest.mark.parametrize("password, ok", [("abc12345", True), ("short1", False), ("allletters", False), ("12345678", False)])
def test_password_rules(password, ok):
    assert (password_problems(password) == []) is ok


def test_plain_password_is_never_stored(auth):
    auth.signup("Asha", "asha", "Travel2026", "employee")
    with sqlite3.connect(auth.settings.sqlite_path) as conn:
        dump = "\n".join(conn.iterdump())
    assert "Travel2026" not in dump


# ---------- sign-up ----------

def test_signup_and_unique_username_case_insensitive(auth):
    user = auth.signup("Asha Rao", "asha", "Travel2026", "employee")
    assert user.role == "employee" and len(user.user_id) == 32
    assert not auth.username_available("ASHA")
    with pytest.raises(UsernameTakenError):
        auth.signup("Someone Else", "Asha", "Other2026", "employee")


def test_two_users_may_choose_the_same_password(auth):
    auth.signup("A", "user_a", "Shared2026", "employee")
    auth.signup("B", "user_b", "Shared2026", "employee")  # no error and nothing revealed


@pytest.mark.parametrize("kwargs, message", [
    (dict(full_name=" ", username="ok_name", password="Pass1234", role="employee"), "name"),
    (dict(full_name="X", username="a b", password="Pass1234", role="employee"), "Username"),
    (dict(full_name="X", username="ok_name", password="weak", role="employee"), "Password needs"),
    (dict(full_name="X", username="ok_name", password="Pass1234", role="admin"), "Role"),
    (dict(full_name="X", username="ok_name", password="Pass1234", role="auditor", auditor_code="wrong"), "auditor access code"),
])
def test_invalid_signups(auth, kwargs, message):
    with pytest.raises(InvalidSignupError, match=message):
        auth.signup(**kwargs)


def test_auditor_signup_needs_the_code(auth):
    assert auth.signup("Ravi", "ravi", "Audit2026", "auditor", "secret-code").role == "auditor"


def test_auditor_signup_disabled_without_configured_code(tmp_path):
    settings = Settings(sqlite_path=tmp_path / "app.db", auditor_signup_code="")
    init_db(settings.sqlite_path)
    with pytest.raises(InvalidSignupError):
        AuthService(settings).signup("X", "xx_user", "Pass1234", "auditor", "")


# ---------- login / sessions ----------

def test_login_logout_and_same_error_for_unknown_user(auth):
    auth.signup("Asha", "asha", "Travel2026", "employee")
    token, user = auth.login("asha", "Travel2026")
    assert auth.user_for_token(token).user_id == user.user_id

    with pytest.raises(InvalidCredentialsError) as wrong_pw:
        auth.login("asha", "Wrong2026")
    with pytest.raises(InvalidCredentialsError) as no_user:
        auth.login("nobody", "Travel2026")
    assert str(wrong_pw.value) == str(no_user.value)

    auth.logout(token)
    assert auth.user_for_token(token) is None


def test_expired_session_is_rejected(auth):
    auth.signup("Asha", "asha", "Travel2026", "employee")
    token, _ = auth.login("asha", "Travel2026")
    with sqlite3.connect(auth.settings.sqlite_path) as conn:
        conn.execute("UPDATE sessions SET expires_at = '2000-01-01T00:00:00+00:00'")
    assert auth.user_for_token(token) is None


# ---------- API ----------

def test_signup_login_me_logout_over_http(api):
    c = api.client
    assert c.get("/api/auth/username-available", params={"username": "neha"}).json()["available"] is True
    created = c.post("/api/auth/signup", json={"full_name": "Neha Singh", "username": "neha",
                                               "password": "Leave2026", "role": "employee"})
    assert created.status_code == 201 and "password" not in created.text
    assert c.get("/api/auth/username-available", params={"username": "NEHA"}).json()["available"] is False
    assert c.post("/api/auth/signup", json={"full_name": "N2", "username": "Neha", "password": "Leave2026",
                                            "role": "employee"}).status_code == 409

    assert c.post("/api/auth/login", json={"username": "neha", "password": "nope1234"}).status_code == 401
    login = c.post("/api/auth/login", json={"username": "neha", "password": "Leave2026"}).json()
    headers = {"Authorization": f"Bearer {login['token']}"}
    me = c.get("/api/auth/me", headers=headers).json()
    assert (me["full_name"], me["role"]) == ("Neha Singh", "employee")

    assert c.post("/api/auth/logout", headers=headers).status_code == 204
    assert c.get("/api/auth/me", headers=headers).status_code == 401


def test_auditor_signup_over_http_requires_code(api):
    body = {"full_name": "Ravi", "username": "ravi_a", "password": "Audit2026", "role": "auditor"}
    assert api.client.post("/api/auth/signup", json=body).status_code == 400
    assert api.client.post("/api/auth/signup", json={**body, "auditor_code": AUDITOR_CODE}).status_code == 201


def test_role_comes_from_the_account_not_the_client(api):
    # an employee token cannot reach auditor endpoints, whatever else the client sends
    headers = {**api.headers("employee"), "X-User-Role": "auditor"}
    assert api.client.get("/api/audit-logs", headers=headers).status_code == 403


def test_audit_log_records_who_asked_and_feedback_is_owner_only(api):
    asked = api.post("/api/ask", json={"question": "How many days of sick leave do I get?"}).json()
    log = api.get(f"/api/audit-logs/{asked['audit_id']}", role="auditor").json()
    assert log["username"] == "test_employee"

    # a second employee cannot rate the first employee's answer
    api.client.post("/api/auth/signup", json={"full_name": "Other", "username": "other_emp",
                                              "password": "Other2026", "role": "employee"})
    other = api.client.post("/api/auth/login", json={"username": "other_emp", "password": "Other2026"}).json()
    fb = api.client.post("/api/feedback", json={"audit_id": asked["audit_id"], "rating": "helpful"},
                         headers={"Authorization": f"Bearer {other['token']}"})
    assert fb.status_code == 404
    assert api.post("/api/feedback", json={"audit_id": asked["audit_id"], "rating": "helpful"}).status_code == 201
