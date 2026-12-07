"""Audit log access, auditors only (FR-08)."""
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status

from backend.core.dependencies import get_audit_service
from backend.core.security import require_auditor
from backend.schemas.feedback import AuditLogList, AuditLogOut
from backend.services.audit_service import AuditNotFoundError, AuditService

router = APIRouter(prefix="/api/audit-logs", tags=["audit"])

Audit = Annotated[AuditService, Depends(get_audit_service)]


@router.get("", response_model=AuditLogList)
def list_audit_logs(
    role: Annotated[str, Depends(require_auditor)],
    audit: Audit,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    endpoint: Literal["ask", "compare"] | None = None,
):
    logs = audit.list_logs(limit=limit, offset=offset, endpoint=endpoint)
    return AuditLogList(logs=logs, count=len(logs), limit=limit, offset=offset)


@router.get("/{audit_id}", response_model=AuditLogOut)
def get_audit_log(audit_id: str, role: Annotated[str, Depends(require_auditor)], audit: Audit):
    try:
        return audit.get_log(audit_id)
    except AuditNotFoundError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Audit record not found")
