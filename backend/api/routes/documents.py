"""Document upload and registry endpoints (FR-01, FR-07)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status

from backend.core.dependencies import get_document_repository, get_ingestion_service
from backend.core.security import get_current_role, require_auditor
from backend.schemas.document import DocumentList, DocumentOut, UploadResponse
from backend.services.access_service import allowed_access_levels, can_access
from backend.services.ingestion_service import IngestionService
from database.repositories import DocumentRepository

router = APIRouter(prefix="/api/docs", tags=["documents"])

Repo = Annotated[DocumentRepository, Depends(get_document_repository)]


@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
def upload_document(
    role: Annotated[str, Depends(require_auditor)],
    ingestion: Annotated[IngestionService, Depends(get_ingestion_service)],
    file: Annotated[UploadFile, File(description="PDF, DOCX or TXT policy document")],
    access_level: Annotated[Literal["public", "restricted"], Form()],
    title: Annotated[str | None, Form()] = None,
    policy_family: Annotated[str | None, Form(description="Same value for all versions of one policy")] = None,
    version: Annotated[str | None, Form()] = None,
    effective_date: Annotated[str | None, Form(description="YYYY-MM-DD")] = None,
    doc_status: Annotated[Literal["approved", "superseded", "draft", "unknown"] | None, Form(alias="status")] = None,
):
    """Upload and index a policy document. Fields left empty are extracted from the document
    where possible; disagreements between form and document are returned as warnings."""
    result = ingestion.ingest_bytes(
        filename=file.filename or "upload",
        content=file.file.read(),
        form_metadata={
            "title": title, "policy_family": policy_family, "version": version,
            "effective_date": effective_date, "status": doc_status, "access_level": access_level,
        },
        uploaded_by_role=role,
    )
    return UploadResponse(
        document=DocumentOut.from_record(result.document),
        chunk_count=result.chunk_count,
        duplicate=result.duplicate,
        warnings=result.warnings,
    )


@router.get("", response_model=DocumentList)
def list_documents(
    role: Annotated[str, Depends(get_current_role)],
    repo: Repo,
    policy_family: str | None = None,
    doc_status: Annotated[str | None, Query(alias="status")] = None,
):
    """Documents visible to the caller's role."""
    docs = repo.list_documents(access_levels=allowed_access_levels(role), policy_family=policy_family, status=doc_status)
    return DocumentList(documents=[DocumentOut.from_record(d) for d in docs], count=len(docs))


@router.get("/{doc_id}", response_model=DocumentOut)
def get_document(doc_id: str, role: Annotated[str, Depends(get_current_role)], repo: Repo):
    doc = repo.get(doc_id)
    # 404 (not 403) for restricted documents, so their existence is not revealed
    if doc is None or not can_access(role, doc):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    return DocumentOut.from_record(doc)


@router.delete("/{doc_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_document(
    doc_id: str,
    role: Annotated[str, Depends(require_auditor)],
    ingestion: Annotated[IngestionService, Depends(get_ingestion_service)],
):
    if not ingestion.delete_document(doc_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
