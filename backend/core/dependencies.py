"""Shared service instances for FastAPI dependency injection.

One VectorStore (one Chroma client) is shared by ingestion and retrieval. Tests replace
these with `app.dependency_overrides`.
"""
from functools import lru_cache

from backend.core.config import Settings, get_settings
from backend.services.audit_service import AuditService
from backend.services.auth_service import AuthService
from backend.services.comparison_service import ComparisonService
from backend.services.generation_service import GenerationService
from backend.services.ingestion_service import IngestionService
from backend.services.retrieval_service import RetrievalService
from database.repositories import DocumentRepository
from retrieval.vector_store import VectorStore


def get_app_settings() -> Settings:
    return get_settings()


@lru_cache
def get_vector_store() -> VectorStore:
    settings = get_settings()
    return VectorStore(settings.chroma_dir, settings.chroma_collection)


@lru_cache
def get_ingestion_service() -> IngestionService:
    return IngestionService(vector_store=get_vector_store())


@lru_cache
def get_generation_service() -> GenerationService:
    return GenerationService(retrieval=RetrievalService(vector_store=get_vector_store()))


@lru_cache
def get_audit_service() -> AuditService:
    return AuditService()


@lru_cache
def get_document_repository() -> DocumentRepository:
    return DocumentRepository(get_settings().sqlite_path)


@lru_cache
def get_comparison_service() -> ComparisonService:
    return ComparisonService(retrieval=RetrievalService(vector_store=get_vector_store()))


@lru_cache
def get_auth_service() -> AuthService:
    return AuthService()
