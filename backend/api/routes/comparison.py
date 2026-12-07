"""Clause comparison endpoint (FR-05, FR-07, FR-08)."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from backend.core.dependencies import get_audit_service, get_comparison_service
from backend.core.security import CurrentUser, get_current_user
from backend.schemas.comparison import CompareRequest, CompareResponse
from backend.services.audit_service import AuditService
from backend.services.comparison_service import ComparisonService, DocumentNotFoundError, SameDocumentError

router = APIRouter(prefix="/api", tags=["comparison"])


@router.post("/compare", response_model=CompareResponse)
def compare(
    request: CompareRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    comparison: Annotated[ComparisonService, Depends(get_comparison_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
):
    """Compare what two documents say about a topic, with citations from each side.

    Both documents must be visible to the caller; a document that is missing or not
    permitted returns 404 either way, so restricted documents are not revealed.
    """
    try:
        response = comparison.compare(request.doc_a_id, request.doc_b_id, request.topic, user.role)
    except SameDocumentError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    except DocumentNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Document not found")
    response.audit_id = audit.log_compare(response, user.role, username=user.username)
    return response
