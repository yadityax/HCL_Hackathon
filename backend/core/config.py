"""Central application settings, loaded from `.env` via pydantic-settings.

Usage:
    from backend.core.config import get_settings
    settings = get_settings()
"""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ---------- LLM ----------
    llm_provider: Literal["openai", "gemini"] = "openai"
    openai_api_key: str = ""
    openai_model: str = "gpt-4.1-mini"
    google_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash"
    llm_temperature: float = 0.0
    llm_max_retries: int = 3
    llm_thinking_budget: int | None = 1024  # Gemini only: caps "thinking" tokens; cuts latency ~3x

    # ---------- Embeddings / reranker ----------
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # ---------- Storage (relative paths resolve against PROJECT_ROOT) ----------
    chroma_dir: Path = Path("data/chroma_db")
    chroma_collection: str = "policy_chunks"
    sqlite_path: Path = Path("data/sqlite/app.db")
    upload_dir: Path = Path("data/uploads")
    sample_policies_dir: Path = Path("data/sample_policies")

    # ---------- Chunking ----------
    chunk_size: int = 800
    chunk_overlap: int = 120

    # ---------- Retrieval ----------
    top_k: int = 5                      # chunks sent to the LLM
    retrieval_candidates: int = 20      # candidates per retriever, before RRF + rerank
    rrf_k: int = 60
    confidence_threshold: float = 0.35  # min cosine similarity of the best passage; below this we abstain
    rerank_threshold: float = 0.05      # min cross-encoder relevance of the best passage (when reranking)
    use_reranker: bool = True

    # ---------- Upload ----------
    max_upload_mb: int = 25
    allowed_extensions: list[str] = [".pdf", ".docx", ".txt"]

    # ---------- Accounts ----------
    auditor_signup_code: str = ""   # required to create an auditor account; empty = auditor signup disabled
    session_ttl_hours: int = 12

    # ---------- Access control ----------
    # role -> access levels that role may read
    role_access_levels: dict[str, list[str]] = {
        "employee": ["public"],
        "auditor": ["public", "restricted"],
    }

    # ---------- Frontend ----------
    backend_url: str = "http://localhost:8000"

    @model_validator(mode="after")
    def _resolve_paths(self) -> "Settings":
        for name in ("chroma_dir", "sqlite_path", "upload_dir", "sample_policies_dir"):
            path = getattr(self, name)
            if not path.is_absolute():
                setattr(self, name, PROJECT_ROOT / path)
        return self

    @property
    def llm_model(self) -> str:
        """Model name of the active provider (recorded in every answer and audit row)."""
        return self.openai_model if self.llm_provider == "openai" else self.gemini_model

    @property
    def llm_api_key(self) -> str:
        return self.openai_api_key if self.llm_provider == "openai" else self.google_api_key

    def ensure_dirs(self) -> None:
        """Create runtime data directories if they do not exist."""
        self.chroma_dir.mkdir(parents=True, exist_ok=True)
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        self.upload_dir.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
