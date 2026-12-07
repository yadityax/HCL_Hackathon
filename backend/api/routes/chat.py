"""Grounded Q&A endpoint (FR-03, FR-06, FR-08)."""
from typing import Annotated

from fastapi import APIRouter, Depends

from backend.core.dependencies import get_audit_service, get_generation_service
from backend.core.security import CurrentUser, get_current_user
from backend.schemas.query import AskRequest
from backend.schemas.response import AskResponse
from backend.services.audit_service import AuditService
from backend.services.generation_service import GenerationService

router = APIRouter(prefix="/api", tags=["q&a"])


@router.post("/ask", response_model=AskResponse)
def ask(
    request: AskRequest,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    generation: Annotated[GenerationService, Depends(get_generation_service)],
    audit: Annotated[AuditService, Depends(get_audit_service)],
):
    """Answer a policy question from documents the caller may access, with citations.

    Every response, including abstentions and errors, is written to the audit log before it
    is returned; if the audit write fails the request fails (no unaudited answers).
    """
    response = generation.ask(request.question, user.role, top_k=request.top_k, doc_ids=request.doc_ids)
    response.audit_id = audit.log_ask(response, user.role, top_k=request.top_k, username=user.username)
    return response
