"""FastAPI application.

Run from the project root:
    uvicorn backend.main:app --reload
Swagger UI: http://localhost:8000/docs
"""
import logging
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse

from backend.api.routes import audit, auth, chat, comparison, documents, evaluation, feedback
from backend.core.config import get_settings
from backend.core.dependencies import get_vector_store
from backend.services.ingestion_service import FileTooLargeError
from database.db_manager import init_db
from document_processing.models import EmptyDocumentError, UnsupportedFileTypeError
from llm.gemini_client import LLMConfigurationError
from retrieval.embeddings import get_embeddings
from retrieval.vector_store import VectorStore

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_dirs()
    init_db(settings.sqlite_path)
    get_embeddings(settings.embedding_model)  # load once at startup, not on the first request
    yield


app = FastAPI(
    title="Policy Compliance Assistant",
    description="Document-grounded policy Q&A with citations, version awareness, access control and audit.",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(chat.router)
app.include_router(comparison.router)
app.include_router(feedback.router)
app.include_router(audit.router)
app.include_router(evaluation.router)


def _error(code: int, exc: Exception) -> JSONResponse:
    return JSONResponse(status_code=code, content={"detail": str(exc)})


@app.exception_handler(UnsupportedFileTypeError)
async def unsupported_type(_: Request, exc: UnsupportedFileTypeError):
    return _error(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, exc)


@app.exception_handler(FileTooLargeError)
async def too_large(_: Request, exc: FileTooLargeError):
    return _error(status.HTTP_413_CONTENT_TOO_LARGE, exc)


@app.exception_handler(EmptyDocumentError)
async def empty_document(_: Request, exc: EmptyDocumentError):
    return _error(status.HTTP_422_UNPROCESSABLE_CONTENT, exc)


@app.exception_handler(LLMConfigurationError)
async def llm_not_configured(_: Request, exc: LLMConfigurationError):
    return _error(status.HTTP_503_SERVICE_UNAVAILABLE, exc)


@app.get("/api/health", tags=["health"])
def health(vector_store: Annotated[VectorStore, Depends(get_vector_store)]):
    settings = get_settings()
    return {
        "status": "ok",
        "indexed_chunks": vector_store.count(),
        "llm_model": settings.llm_model,
        "embedding_model": settings.embedding_model,
        "llm_provider": settings.llm_provider,
        "llm_configured": bool(settings.llm_api_key),
    }
