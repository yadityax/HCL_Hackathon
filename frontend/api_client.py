"""Thin HTTP client for the FastAPI backend. Authenticated calls send the login token."""
import os
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000").rstrip("/")


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(f"{status}: {detail}")
        self.status = status
        self.detail = detail


class SessionExpired(ApiError):
    """The login token is missing, expired or revoked; the user must log in again."""


class ApiClient:
    def __init__(self, token: str | None = None, role: str = "", base_url: str = BACKEND_URL):
        self.token = token
        self.role = role
        self.base_url = base_url

    def _request(self, method: str, path: str, timeout: int = 30, **kwargs) -> Any:
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else {}
        try:
            resp = requests.request(method, f"{self.base_url}{path}", headers=headers, timeout=timeout, **kwargs)
        except requests.ConnectionError:
            raise ApiError(0, f"Cannot reach the backend at {self.base_url}. Is uvicorn running?")
        except requests.Timeout:
            raise ApiError(0, "The backend took too long to respond.")
        if resp.status_code >= 400:
            try:
                detail = resp.json().get("detail", resp.text)
            except ValueError:
                detail = resp.text
            if resp.status_code == 401 and self.token:
                raise SessionExpired(401, str(detail))
            raise ApiError(resp.status_code, str(detail))
        return resp.json() if resp.content else None

    # ---------- system ----------
    def health(self) -> dict:
        return self._request("GET", "/api/health", timeout=5)

    # ---------- accounts ----------
    def username_available(self, username: str) -> dict:
        return self._request("GET", "/api/auth/username-available", params={"username": username}, timeout=5)

    def signup(self, full_name: str, username: str, password: str, role: str, auditor_code: str = "") -> dict:
        return self._request("POST", "/api/auth/signup", json={
            "full_name": full_name, "username": username, "password": password,
            "role": role, "auditor_code": auditor_code,
        })

    def login(self, username: str, password: str) -> dict:
        return self._request("POST", "/api/auth/login", json={"username": username, "password": password})

    def me(self) -> dict:
        return self._request("GET", "/api/auth/me", timeout=5)

    def logout(self) -> None:
        self._request("POST", "/api/auth/logout")

    # ---------- documents ----------
    def list_documents(self, status: str | None = None, policy_family: str | None = None) -> list[dict]:
        params = {k: v for k, v in {"status": status, "policy_family": policy_family}.items() if v}
        return self._request("GET", "/api/docs", params=params)["documents"]

    def upload_document(self, filename: str, content: bytes, mime: str, form: dict[str, str]) -> dict:
        data = {k: v for k, v in form.items() if v}
        return self._request("POST", "/api/docs/upload", timeout=300,
                             files={"file": (filename, content, mime)}, data=data)

    def delete_document(self, doc_id: str) -> None:
        self._request("DELETE", f"/api/docs/{doc_id}")

    # ---------- Q&A / comparison ----------
    def ask(self, question: str, top_k: int | None = None) -> dict:
        body = {"question": question, **({"top_k": top_k} if top_k else {})}
        return self._request("POST", "/api/ask", timeout=120, json=body)

    def compare(self, doc_a_id: str, doc_b_id: str, topic: str) -> dict:
        return self._request("POST", "/api/compare", timeout=120,
                             json={"doc_a_id": doc_a_id, "doc_b_id": doc_b_id, "topic": topic})

    # ---------- feedback / audit ----------
    def feedback(self, audit_id: str, rating: str, comment: str = "") -> dict:
        return self._request("POST", "/api/feedback", json={"audit_id": audit_id, "rating": rating, "comment": comment})

    def audit_logs(self, limit: int = 50, offset: int = 0, endpoint: str | None = None) -> list[dict]:
        params = {"limit": limit, "offset": offset, **({"endpoint": endpoint} if endpoint else {})}
        return self._request("GET", "/api/audit-logs", params=params)["logs"]

    def audit_log(self, audit_id: str) -> dict:
        return self._request("GET", f"/api/audit-logs/{audit_id}")

    # ---------- evaluation ----------
    def evaluation_runs(self) -> list[dict]:
        return self._request("GET", "/api/evaluation/runs")

    def evaluation_run(self, run_id: str) -> dict:
        return self._request("GET", f"/api/evaluation/runs/{run_id}")
