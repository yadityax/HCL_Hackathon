"""SQLite schema and storage-level record models.

Tables:
- documents  : registry of every ingested policy file and its version metadata (FR-01, FR-04, FR-07)
- audit_logs : one row per /ask or /compare request, enough to reproduce the answer (FR-08)
- feedback   : reviewer feedback linked to an audit row (FR-08)
- users      : accounts (unique username, scrypt password hash, role) (FR-07)
- sessions   : login sessions; only a SHA-256 hash of each token is stored

Audit rows store chunk IDs rather than chunk text, so restricted passages are never
copied into logs (FR-07).
"""
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class DocStatus(StrEnum):
    APPROVED = "approved"
    SUPERSEDED = "superseded"
    DRAFT = "draft"
    UNKNOWN = "unknown"


class AccessLevel(StrEnum):
    PUBLIC = "public"
    RESTRICTED = "restricted"


class Role(StrEnum):
    EMPLOYEE = "employee"
    AUDITOR = "auditor"


class Endpoint(StrEnum):
    ASK = "ask"
    COMPARE = "compare"


class AnswerStatus(StrEnum):
    ANSWERED = "answered"
    ABSTAINED = "abstained"
    NEEDS_CLARIFICATION = "needs_clarification"
    CONFLICT = "conflict"
    FORBIDDEN = "forbidden"
    ERROR = "error"


class Rating(StrEnum):
    HELPFUL = "helpful"
    NOT_HELPFUL = "not_helpful"


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    doc_id            TEXT PRIMARY KEY,
    title             TEXT NOT NULL,
    policy_family     TEXT NOT NULL,
    version           TEXT NOT NULL DEFAULT 'unknown',
    effective_date    TEXT NOT NULL DEFAULT 'unknown',
    status            TEXT NOT NULL DEFAULT 'unknown'
                      CHECK (status IN ('approved', 'superseded', 'draft', 'unknown')),
    access_level      TEXT NOT NULL DEFAULT 'public'
                      CHECK (access_level IN ('public', 'restricted')),
    filename          TEXT NOT NULL,
    file_path         TEXT NOT NULL,
    file_type         TEXT NOT NULL,
    file_hash         TEXT NOT NULL UNIQUE,
    source            TEXT NOT NULL DEFAULT 'upload',
    source_url        TEXT,
    page_count        INTEGER NOT NULL DEFAULT 0,
    chunk_count       INTEGER NOT NULL DEFAULT 0,
    uploaded_by_role  TEXT NOT NULL DEFAULT 'auditor',
    uploaded_at       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_documents_family ON documents (policy_family);
CREATE INDEX IF NOT EXISTS idx_documents_access ON documents (access_level);

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_id               TEXT PRIMARY KEY,
    created_at             TEXT NOT NULL,
    endpoint               TEXT NOT NULL CHECK (endpoint IN ('ask', 'compare')),
    user_role              TEXT NOT NULL,
    username               TEXT NOT NULL DEFAULT '',
    question               TEXT NOT NULL,
    answer_status          TEXT NOT NULL,
    answer                 TEXT NOT NULL DEFAULT '',
    citations_json         TEXT NOT NULL DEFAULT '[]',
    retrieved_chunk_ids    TEXT NOT NULL DEFAULT '[]',
    retrieval_scores       TEXT NOT NULL DEFAULT '[]',
    doc_ids                TEXT NOT NULL DEFAULT '[]',
    version_warnings       TEXT NOT NULL DEFAULT '[]',
    contains_restricted    INTEGER NOT NULL DEFAULT 0,
    llm_model              TEXT NOT NULL DEFAULT '',
    embedding_model        TEXT NOT NULL DEFAULT '',
    prompt_version         TEXT NOT NULL DEFAULT '',
    top_k                  INTEGER NOT NULL DEFAULT 0,
    confidence_threshold   REAL NOT NULL DEFAULT 0,
    latency_ms             INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs (created_at);

CREATE TABLE IF NOT EXISTS feedback (
    feedback_id   TEXT PRIMARY KEY,
    audit_id      TEXT NOT NULL REFERENCES audit_logs (audit_id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL,
    user_role     TEXT NOT NULL,
    rating        TEXT NOT NULL CHECK (rating IN ('helpful', 'not_helpful')),
    comment       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_feedback_audit ON feedback (audit_id);

CREATE TABLE IF NOT EXISTS users (
    user_id        TEXT PRIMARY KEY,
    username       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name      TEXT NOT NULL,
    password_hash  TEXT NOT NULL,
    role           TEXT NOT NULL CHECK (role IN ('employee', 'auditor')),
    created_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash  TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);
"""

# Columns added after the first release; init_db adds them to existing databases.
MIGRATIONS = {
    "audit_logs": {"username": "TEXT NOT NULL DEFAULT ''"},
}

# Audit columns stored as JSON text; repositories (de)serialize them.
AUDIT_JSON_FIELDS = (
    "citations_json",
    "retrieved_chunk_ids",
    "retrieval_scores",
    "doc_ids",
    "version_warnings",
)


class DocumentRecord(BaseModel):
    doc_id: str
    title: str
    policy_family: str
    version: str = "unknown"
    effective_date: str = "unknown"
    status: DocStatus = DocStatus.UNKNOWN
    access_level: AccessLevel = AccessLevel.PUBLIC
    filename: str
    file_path: str
    file_type: str
    file_hash: str
    source: str = "upload"
    source_url: str | None = None
    page_count: int = 0
    chunk_count: int = 0
    uploaded_by_role: str = Role.AUDITOR
    uploaded_at: str = Field(default_factory=utc_now)


class AuditLogRecord(BaseModel):
    audit_id: str
    created_at: str = Field(default_factory=utc_now)
    endpoint: Endpoint
    user_role: str
    username: str = ""
    question: str
    answer_status: str
    answer: str = ""
    citations_json: list[dict[str, Any]] = Field(default_factory=list)
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    retrieval_scores: list[float] = Field(default_factory=list)
    doc_ids: list[str] = Field(default_factory=list)
    version_warnings: list[str] = Field(default_factory=list)
    contains_restricted: bool = False
    llm_model: str = ""
    embedding_model: str = ""
    prompt_version: str = ""
    top_k: int = 0
    confidence_threshold: float = 0.0
    latency_ms: int = 0


class FeedbackRecord(BaseModel):
    feedback_id: str
    audit_id: str
    created_at: str = Field(default_factory=utc_now)
    user_role: str
    rating: Rating
    comment: str = ""


class UserRecord(BaseModel):
    user_id: str
    username: str
    full_name: str
    password_hash: str
    role: Role
    created_at: str = Field(default_factory=utc_now)


class SessionRecord(BaseModel):
    token_hash: str
    user_id: str
    created_at: str = Field(default_factory=utc_now)
    expires_at: str
