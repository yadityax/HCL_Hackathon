"""Data-access layer: all SQL lives here; services work with record models only."""
import json
import sqlite3
import uuid
from pathlib import Path

from database.db_manager import get_connection
from database.models import (
    AUDIT_JSON_FIELDS,
    AuditLogRecord,
    DocStatus,
    DocumentRecord,
    FeedbackRecord,
    SessionRecord,
    UserRecord,
)


def new_id() -> str:
    return uuid.uuid4().hex


class DocumentRepository:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = db_path

    def insert(self, doc: DocumentRecord) -> DocumentRecord:
        data = doc.model_dump(mode="json")
        cols = ", ".join(data)
        placeholders = ", ".join(f":{k}" for k in data)
        with get_connection(self.db_path) as conn:
            conn.execute(f"INSERT INTO documents ({cols}) VALUES ({placeholders})", data)
        return doc

    def get(self, doc_id: str) -> DocumentRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM documents WHERE doc_id = ?", (doc_id,)).fetchone()
        return DocumentRecord(**dict(row)) if row else None

    def get_by_hash(self, file_hash: str) -> DocumentRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM documents WHERE file_hash = ?", (file_hash,)).fetchone()
        return DocumentRecord(**dict(row)) if row else None

    def list_documents(
        self,
        access_levels: list[str] | None = None,
        policy_family: str | None = None,
        status: DocStatus | str | None = None,
    ) -> list[DocumentRecord]:
        """List documents, optionally restricted to the access levels a role may see."""
        clauses, params = [], []
        if access_levels is not None:
            if not access_levels:
                return []
            clauses.append(f"access_level IN ({', '.join('?' * len(access_levels))})")
            params.extend(access_levels)
        if policy_family:
            clauses.append("policy_family = ?")
            params.append(policy_family)
        if status:
            clauses.append("status = ?")
            params.append(str(status))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM documents {where} ORDER BY policy_family, uploaded_at"
        with get_connection(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [DocumentRecord(**dict(r)) for r in rows]

    def update_status(self, doc_id: str, status: DocStatus | str) -> None:
        with get_connection(self.db_path) as conn:
            conn.execute("UPDATE documents SET status = ? WHERE doc_id = ?", (str(status), doc_id))

    def update_counts(self, doc_id: str, page_count: int, chunk_count: int) -> None:
        with get_connection(self.db_path) as conn:
            conn.execute(
                "UPDATE documents SET page_count = ?, chunk_count = ? WHERE doc_id = ?",
                (page_count, chunk_count, doc_id),
            )

    def delete(self, doc_id: str) -> bool:
        with get_connection(self.db_path) as conn:
            cur = conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        return cur.rowcount > 0


class AuditRepository:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = db_path

    @staticmethod
    def _from_row(row: sqlite3.Row) -> AuditLogRecord:
        data = dict(row)
        for field in AUDIT_JSON_FIELDS:
            data[field] = json.loads(data[field])
        return AuditLogRecord(**data)

    def insert(self, log: AuditLogRecord) -> AuditLogRecord:
        data = log.model_dump(mode="json")
        for field in AUDIT_JSON_FIELDS:
            data[field] = json.dumps(data[field], ensure_ascii=False)
        data["contains_restricted"] = int(data["contains_restricted"])
        cols = ", ".join(data)
        placeholders = ", ".join(f":{k}" for k in data)
        with get_connection(self.db_path) as conn:
            conn.execute(f"INSERT INTO audit_logs ({cols}) VALUES ({placeholders})", data)
        return log

    def get(self, audit_id: str) -> AuditLogRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM audit_logs WHERE audit_id = ?", (audit_id,)).fetchone()
        return self._from_row(row) if row else None

    def list_logs(self, limit: int = 50, offset: int = 0, endpoint: str | None = None) -> list[AuditLogRecord]:
        sql = "SELECT * FROM audit_logs"
        params: list = []
        if endpoint:
            sql += " WHERE endpoint = ?"
            params.append(endpoint)
        sql += " ORDER BY created_at DESC LIMIT ? OFFSET ?"
        params.extend([limit, offset])
        with get_connection(self.db_path) as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._from_row(r) for r in rows]


class FeedbackRepository:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = db_path

    def insert(self, fb: FeedbackRecord) -> FeedbackRecord:
        """Insert feedback. Raises sqlite3.IntegrityError if audit_id does not exist."""
        data = fb.model_dump(mode="json")
        cols = ", ".join(data)
        placeholders = ", ".join(f":{k}" for k in data)
        with get_connection(self.db_path) as conn:
            conn.execute(f"INSERT INTO feedback ({cols}) VALUES ({placeholders})", data)
        return fb

    def list_for_audit(self, audit_id: str) -> list[FeedbackRecord]:
        with get_connection(self.db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM feedback WHERE audit_id = ? ORDER BY created_at", (audit_id,)
            ).fetchall()
        return [FeedbackRecord(**dict(r)) for r in rows]

    def summary(self) -> dict[str, int]:
        """Counts per rating, used by the evaluation dashboard."""
        with get_connection(self.db_path) as conn:
            rows = conn.execute("SELECT rating, COUNT(*) AS n FROM feedback GROUP BY rating").fetchall()
        return {r["rating"]: r["n"] for r in rows}


class UserRepository:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = db_path

    def insert(self, user: UserRecord) -> UserRecord:
        """Insert a user. Raises sqlite3.IntegrityError if the username is taken (case-insensitive)."""
        data = user.model_dump(mode="json")
        cols = ", ".join(data)
        placeholders = ", ".join(f":{k}" for k in data)
        with get_connection(self.db_path) as conn:
            conn.execute(f"INSERT INTO users ({cols}) VALUES ({placeholders})", data)
        return user

    def get(self, user_id: str) -> UserRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
        return UserRecord(**dict(row)) if row else None

    def get_by_username(self, username: str) -> UserRecord | None:
        with get_connection(self.db_path) as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (username.strip(),)).fetchone()
        return UserRecord(**dict(row)) if row else None

    def username_exists(self, username: str) -> bool:
        return self.get_by_username(username) is not None


class SessionRepository:
    def __init__(self, db_path: Path | str | None = None):
        self.db_path = db_path

    def insert(self, session: SessionRecord) -> SessionRecord:
        data = session.model_dump(mode="json")
        with get_connection(self.db_path) as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at) "
                "VALUES (:token_hash, :user_id, :created_at, :expires_at)", data,
            )
        return session

    def get_active_user(self, token_hash: str, now_iso: str) -> UserRecord | None:
        """The user owning an unexpired session, or None."""
        with get_connection(self.db_path) as conn:
            row = conn.execute(
                "SELECT u.* FROM sessions s JOIN users u ON u.user_id = s.user_id "
                "WHERE s.token_hash = ? AND s.expires_at > ?", (token_hash, now_iso),
            ).fetchone()
        return UserRecord(**dict(row)) if row else None

    def delete(self, token_hash: str) -> None:
        with get_connection(self.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    def delete_expired(self, now_iso: str) -> None:
        with get_connection(self.db_path) as conn:
            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now_iso,))
