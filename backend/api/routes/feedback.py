"""Reviewer feedback on answers (FR-08)."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from backend.core.dependencies import get_audit_service
from backend.core.security import CurrentUser, get_current_user
from backend.schemas.feedback import FeedbackRequest, FeedbackResponse
from backend.services.audit_service import AuditNotFoundError, AuditService

router = APIRouter(prefix="/api", tags=["feedback"])


@router.post("/feedback", response_model=FeedbackResponse, status_code=status.HTTP_201_CREATED)
def submit_feedback(
    request: FeedbackRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
):
    try:
        fb = audit.add_feedback(request.audit_id, user.role, request.rating, request.comment, username=user.username)
    except AuditNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit record not found")
    return FeedbackResponse(feedback_id=fb.feedback_id, audit_id=fb.audit_id, rating=fb.rating)
