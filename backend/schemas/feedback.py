"""Feedback and audit-log API schemas (FR-08)."""
from typing import Literal

from pydantic import BaseModel, Field

from database.models import AuditLogRecord, FeedbackRecord


class FeedbackRequest(BaseModel):
    audit_id: str
    rating: Literal["helpful", "not_helpful"]
    comment: str = Field(default="", max_length=2000)


class FeedbackResponse(BaseModel):
    feedback_id: str
    audit_id: str
    rating: str


class AuditLogOut(AuditLogRecord):
    feedback: list[FeedbackRecord] = Field(default_factory=list)


class AuditLogList(BaseModel):
    logs: list[AuditLogOut]
    count: int
    limit: int
    offset: int
